import json
from datetime import timedelta

from django.contrib.gis.db import models
from django.db import connection
from django.core.validators import MinValueValidator
from django.contrib.gis.measure import Distance
from django.contrib.gis.db.models.functions import Distance as DistanceFunction
from django.contrib.auth.models import User


# Gym coverage ("gym deserts") analysis, done entirely inside PostGIS.
# Raw SQL is used because Django's ORM has no ST_Buffer/ST_ConcaveHull functions.
# All user input is passed as query parameters (%(name)s), never formatted into the string,
# so the query is safe from SQL injection.
#
# Steps:
#   1. gyms    - every gym projected to Irish Transverse Mercator (EPSG:2157) so distances are in metres
#   2. study   - the area being analysed: a chosen Area polygon, or the concave hull around all gyms
#   3. covered - a circle of radius_m round each gym near the study area, merged into one shape (ST_Union)
#   4. result  - study area minus covered area = gaps; also the areas (m2) and GeoJSON for the map
COVERAGE_SQL = """
WITH gyms AS (
    SELECT ST_Transform(location, 2157) AS geom
    FROM gyms_gym
),
study AS (
    SELECT CASE
        WHEN %(area_id)s::integer IS NULL
            THEN (SELECT ST_ConcaveHull(ST_Collect(geom), 0.2) FROM gyms)
        ELSE (SELECT ST_Transform(boundary, 2157) FROM gyms_area WHERE id = %(area_id)s::integer)
    END AS geom
),
covered AS (
    SELECT ST_Union(ST_Buffer(g.geom, %(radius)s)) AS geom
    FROM gyms g, study s
    WHERE ST_DWithin(g.geom, s.geom, %(radius)s)
)
SELECT
    ST_Area(s.geom) AS study_m2,
    COALESCE(ST_Area(gap.geom), 0) AS gap_m2,
    ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(gap.geom, 10), 4326), 6) AS gap_geojson,
    ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(cov.geom, 10), 4326), 6) AS covered_geojson
FROM study s
CROSS JOIN LATERAL (
    SELECT COALESCE(geom, ST_GeomFromText('POLYGON EMPTY', 2157)) AS geom FROM covered
) c
CROSS JOIN LATERAL (SELECT ST_CollectionExtract(ST_Difference(s.geom, c.geom), 3) AS geom) gap
CROSS JOIN LATERAL (SELECT ST_CollectionExtract(ST_Intersection(s.geom, c.geom), 3) AS geom) cov;
"""


class GymManager(models.Manager):
    """Custom manager for Gym model with spatial queries"""

    def within_radius(self, point, radius_km):
        """Find Gyms within radius of a point"""
        return self.filter(
            location__distance_lte=(point, Distance(km=radius_km))
        )
    
    
    
    def with_distance(self, point):
        """Annotate each gym with its distance from point (gym.distance.m gives metres)."""
        return self.annotate(distance=DistanceFunction("location", point))

    def nearest(self,point, limit=15):
        """Used to find the nearest gym to a given point with a limit of 15 gyms"""
        return  self.filter(location__isnull=False).annotate(
        distance=DistanceFunction("location", point)
    ).order_by("distance")[:limit] 
        
     
    def open_24_hours(self):
        """Used to find 24 hour gyms"""
        return self.filter(is_24_hours_open=True)
    
    def in_area(self, area):
        """This function is used to find the gyms within a given area."""
        return self.filter(location__within=area.boundary)
    
    def coverage(self, radius_m, area_id=None):
        """
        Find the parts of a study area with no gym within radius_m metres ("gym deserts").
        Uses the given Area (by id), or the concave hull around all gyms when area_id is None.
        Returns a dict of stats + GeoJSON geometries, or None if the study area has no size
        (e.g. fewer than 3 gyms, so no hull can be drawn).
        """
        with connection.cursor() as cursor:
            cursor.execute(COVERAGE_SQL, {"radius": radius_m, "area_id": area_id})
            study_m2, gap_m2, gap_geojson, covered_geojson = cursor.fetchone()

        if not study_m2:
            return None

        return {
            "area_km2": round(study_m2 / 1_000_000, 2),
            "gap_km2": round(gap_m2 / 1_000_000, 2),
            "coverage_percent": round(100 * (1 - gap_m2 / study_m2), 1),
            "gaps": json.loads(gap_geojson) if gap_m2 > 0 and gap_geojson else None,
            "covered": json.loads(covered_geojson) if gap_m2 < study_m2 and covered_geojson else None,
        }

    def along_route(self, route, buffer_m=500):
        """Gyms within buffer_m metres of the route, closest first."""
        return self.annotate(
            distance=DistanceFunction("location", route.path)
        ).filter(distance__lte=Distance(m=buffer_m)).order_by("distance")


class Facility(models.Model):
    """
    The facility model shows what facilities a gym has. Can be used as a filter for users.
    """
    
    name = models.CharField(max_length=200, unique=True)
    description = models.TextField(blank=True)
    
    def __str__(self):
        return self.name
   
   
class Gym(models.Model):
        """This model represents the gyms attributes like name, location, opening and closing times, and facilities."""
        
        name = models.CharField(max_length=200)
        location = models.PointField( srid=4326)
        opening_time = models.TimeField(null=True, blank=True)
        closing_time = models.TimeField(null=True, blank=True)
        is_24_hours_open = models.BooleanField(default=False)# checks if a gym is open for 24 hours
        facilities = models.ManyToManyField(Facility, related_name='gyms', blank=True)
        website = models.URLField(blank=True)
        address = models.CharField(max_length=400, blank=True)
        monthly_price =  models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(0)], blank=True, null=True)
        # OpenStreetMap reference like "node/123456" for gyms imported by import_osm_gyms; blank for gyms added by hand
        osm_ref = models.CharField(max_length=32, unique=True, null=True, blank=True)
            
        objects = GymManager()
        
        class Meta:
            ordering = ['name']
            
        def __str__(self):
            return self.name
        
class Area(models.Model):
    """A named area of Dublin, stored as a polygon boundary."""

    name = models.CharField(max_length=200, unique=True)
    boundary = models.PolygonField(srid=4326)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name
    
class Route(models.Model):
    """The route model represents a path a user can take to get to a gym"""
    name = models.CharField(max_length=200)
    path = models.LineStringField(srid=4326)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='routes')

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Visit(models.Model):
    """
    A check-in: a user confirmed they were at a gym.
    Created through geofencing - the app notices the user is near a gym and asks
    them to check in; the server re-checks the distance before saving.
    """
    CHECKIN_RADIUS_M = 100                  # must be this close to the gym to check in
    CHECKIN_COOLDOWN = timedelta(hours=1)   # one check-in per gym per hour

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='visits')
    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name='visits')
    location = models.PointField(srid=4326)  # where the user was when they checked in
    distance_m = models.FloatField()          # how far from the gym they were, in metres
    visited_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-visited_at']

    def __str__(self):
        return f"{self.user.username} at {self.gym.name} ({self.visited_at:%Y-%m-%d %H:%M})"
