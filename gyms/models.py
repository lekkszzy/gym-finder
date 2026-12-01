import json
from datetime import timedelta

from django.contrib.gis.db import models
from django.core.validators import MinValueValidator
from django.contrib.gis.measure import Distance
from django.contrib.gis.db.models import Collect, Union
from django.contrib.gis.db.models.functions import Distance as DistanceFunction, GeoFunc, Transform
from django.contrib.gis.geos import GEOSGeometry
from django.db.models import Value
from django.contrib.auth.models import User


# Irish Transverse Mercator: a projection measured in metres and accurate for Ireland.
# Buffers and areas are calculated in it so that "1000" means 1000 metres, not degrees.
ITM_SRID = 2157
ITM_GEOMETRY = models.GeometryField(srid=ITM_SRID)   # output type for the custom functions below


class Buffer(GeoFunc):
    """PostGIS ST_Buffer(geometry, distance). GeoDjango has no built-in Buffer function."""
    function = "ST_Buffer"


class ConcaveHull(GeoFunc):
    """PostGIS ST_ConcaveHull(geometry, target): a 'shrink-wrapped' outline around points."""
    function = "ST_ConcaveHull"


def to_geojson(geometry):
    """
    Simplify (10 m tolerance) and convert an ITM geometry to a WGS84 GeoJSON dict for Leaflet.
    Coordinates are rounded to 6 decimal places (about 10 cm) to keep the response small.
    """
    simplified = geometry.simplify(10, preserve_topology=True)
    wgs84 = simplified.transform(4326, clone=True)
    return json.loads(wgs84.geojson, parse_float=lambda number: round(float(number), 6))


class GymQuerySet(models.QuerySet):
    """
    Spatial queries for gyms. Because these are QuerySet methods (not Manager methods) they can be
    chained after filters, e.g. Gym.objects.filter(is_24_hours_open=True).nearest(point).
    """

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
    
    def coverage(self, radius_m, area=None):
        """
        Find the parts of a study area with no gym within radius_m metres ("gym deserts").

        The study area is the given Area, or a concave hull around all gyms if area is None.
        Only the gyms in this queryset count as coverage, so filtered gyms can be analysed
        (e.g. "gym deserts for 24/7 gyms").
        Steps (heavy work done in PostGIS, the final overlay with GEOS):
          1. study   - the area being analysed, projected to ITM (metres)
          2. covered - ST_Union of a radius_m buffer round every gym near the study area
          3. gaps    - study minus covered; plus areas and GeoJSON for the map
        Returns a dict of stats + GeoJSON geometries, or None if the study area has no size
        (e.g. fewer than 3 gyms, so no hull can be drawn).
        """
        if area is not None:
            study = area.boundary.transform(ITM_SRID, clone=True)
        else:
            # Hull around ALL gyms, so the study area stays the same when the gyms are filtered
            study = self.model.objects.aggregate(
                hull=ConcaveHull(Collect(Transform("location", ITM_SRID)), Value(0.2), output_field=ITM_GEOMETRY)
            )["hull"]

        if study is None or study.area == 0:
            return None

        covered = (
            self.annotate(itm_location=Transform("location", ITM_SRID))
            .filter(itm_location__dwithin=(study, radius_m))   # only gyms that can reach the study area
            .aggregate(covered=Union(Buffer("itm_location", Value(radius_m), output_field=ITM_GEOMETRY)))["covered"]
        ) or GEOSGeometry("POLYGON EMPTY", srid=ITM_SRID)

        gaps = study.difference(covered)
        covered_part = study.intersection(covered)
        coverage_percent = 100 * (1 - gaps.area / study.area)

        return {
            "area_km2": round(study.area / 1_000_000, 2),
            "gap_km2": round(gaps.area / 1_000_000, 2),
            "coverage_percent": round(coverage_percent, 1),
            "gaps": to_geojson(gaps) if not gaps.empty else None,
            "covered": to_geojson(covered_part) if not covered_part.empty else None,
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
            
        objects = GymQuerySet.as_manager()
        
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