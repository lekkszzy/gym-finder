from django.contrib.gis.geos import Point
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly, IsAdminUser
from rest_framework.response import Response
from rest_framework_gis.pagination import GeoJsonPagination

from .filters import GymFilter
from .models import Gym, Area, Route, Facility, Visit
from .serializers import (
    GymSerializer, AreaSerializer, RouteSerializer, FacilitySerializer, VisitSerializer, CheckInSerializer,
)
from .permissions import IsOwnerOrReadOnly, ReadOnly

class GymListCreateView(generics.ListCreateAPIView):
    """
    List all gyms or create a new gym.
    """
    queryset = Gym.objects.all()
    serializer_class = GymSerializer
    permission_classes = [IsAdminUser | ReadOnly]
    filterset_class = GymFilter   # ?open_24_7, ?open_now, ?max_price, ?facilities
    search_fields = ['name', 'address', 'facilities__name']
    ordering_fields = ['name', 'monthly_price']
    ordering = ['name']
    pagination_class = GeoJsonPagination


class GymDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete a gym instance
    """
    queryset = Gym.objects.all()
    serializer_class = GymSerializer
    permission_classes = [IsAdminUser | ReadOnly]


class AreaListCreateView(generics.ListCreateAPIView):
    """
    List all areas or create a new area.
    """
    queryset = Area.objects.all()
    serializer_class = AreaSerializer
    permission_classes = [IsAdminUser | ReadOnly]
    search_fields = ['name']
    ordering_fields = ['name']
    ordering = ['name']
    pagination_class = GeoJsonPagination


class AreaDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete an area instance
    """
    queryset = Area.objects.all()
    serializer_class = AreaSerializer
    permission_classes = [IsAdminUser | ReadOnly]


class FacilityListCreateView(generics.ListCreateAPIView):
    """
    List all facilities or create a new facility.
    """
    queryset = Facility.objects.all()
    serializer_class = FacilitySerializer
    permission_classes = [IsAdminUser | ReadOnly]
    search_fields = ['name']
    ordering_fields = ['name']
    ordering = ['name']


class FacilityDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete a facility instance
    """
    queryset = Facility.objects.all()
    serializer_class = FacilitySerializer
    permission_classes = [IsAdminUser | ReadOnly]


class RouteListCreateView(generics.ListCreateAPIView):
    """
    List all routes or create a new route.
    """
    queryset = Route.objects.all()
    serializer_class = RouteSerializer
    search_fields = ['name']
    ordering_fields = ['name']
    ordering = ['name']
    pagination_class = GeoJsonPagination

    def perform_create(self, serializer):
        # code is from https://www.django-rest-framework.org/api-guide/generic-views/#save-and-deletion-hooks
        serializer.save(owner=self.request.user)


class RouteDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete a route instance
    """
    queryset = Route.objects.all()
    serializer_class = RouteSerializer
    permission_classes = [IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly]
    
    
    
def filter_gyms(request):
    """
    Apply the attribute filters (?open_24_7, ?open_now, ?max_price, ?facilities) to all gyms.
    Returns (queryset, None), or (None, 400 error response) if a filter value is invalid.
    """
    gym_filter = GymFilter(request.query_params, queryset=Gym.objects.all())
    if not gym_filter.is_valid():
        return None, Response(
            {"error": "Invalid filter value.", "details": gym_filter.errors},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return gym_filter.qs, None


def parse_search_parameters(data, include_radius=False):
    """
    Validate lat, lng (and radius_km if include_radius is True) from the request.
    Returns (values, None) if valid, or (None, 400 error response) if not.
    """
    try:
        lat = float(data["lat"])
        lng = float(data["lng"])
    except (KeyError, TypeError, ValueError):
        return None, Response(
            {"error": "Provide numeric lat and lng values."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    radius_km = None
    if include_radius:
        try:
            radius_km = float(data.get("radius_km", 5))  # Default radius is 5 km
        except (TypeError, ValueError):
            return None, Response(
                {"error": "radius_km must be a number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    if not 51 <= lat <= 56 or not -11 <= lng <= -5:
        return None, Response(
            {"error": "Location must be in Ireland (latitude 51 to 56, longitude -11 to -5)."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if include_radius and not 0 < radius_km <= 50:# max  50 km 
        return None, Response(
            {"error": "radius_km must be greater than 0 and no more than 50."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return (lat, lng, radius_km), None


@api_view(["GET"])
def nearest_gyms(request):
    """GET /api/gyms/nearest/?lat=53.3498&lng=-6.2603&limit=5"""
    parameters, error = parse_search_parameters(request.query_params)
    if error:
        return error

    lat, lng, _ = parameters

    try:
        limit = int(request.query_params.get("limit", 5))
    except (TypeError, ValueError):
        return Response({"error": "limit must be a whole number."}, status=status.HTTP_400_BAD_REQUEST)

    if not 1 <= limit <= 50:
        return Response({"error": "limit must be between 1 and 50."}, status=status.HTTP_400_BAD_REQUEST)

    gyms, error = filter_gyms(request)
    if error:
        return error

    search_point = Point(lng, lat, srid=4326)
    gyms = gyms.nearest(search_point, limit)
    results = GymSerializer(gyms, many=True).data

    return Response({
        "search_point": {"lat": lat, "lng": lng},
        "total_found": len(results["features"]),
        "gyms": results,
    })

@api_view(["GET"])
def gyms_within_radius(request):
    """GET /api/gyms/within-radius/?lat=53.3498&lng=-6.2603&radius_km=5"""
    parameters, error = parse_search_parameters(request.query_params, include_radius=True)
    if error:
        return error

    lat, lng, radius_km = parameters
    gyms, error = filter_gyms(request)
    if error:
        return error

    search_point = Point(lng, lat, srid=4326)
    gyms = gyms.within_radius(search_point, radius_km)
    results = GymSerializer(gyms, many=True).data

    return Response({
        "search_point": {"lat": lat, "lng": lng},
        "radius_km": radius_km,
        "total_found": len(results["features"]),
        "gyms": results,
    })
    
    
@api_view(["GET"])
def gyms_in_area(request, pk):
    """GET /api/areas/<pk>/gyms/"""
    area = get_object_or_404(Area, pk=pk)    # returns a 404 if the area doesn't exist

    gyms, error = filter_gyms(request)
    if error:
        return error

    gyms = gyms.in_area(area)
    results = GymSerializer(gyms, many=True).data                          

    return Response({
        "area": area.name,
        "total_found": len(results["features"]),
        "gyms": results,
    })
    
    
    
@api_view(["GET"])
def gyms_along_route(request, pk):
    """GET /api/routes/<pk>/gyms/?buffer_m=500"""
    route = get_object_or_404(Route, pk=pk)

    try:
       buffer_m = float(request.query_params.get("buffer_m", 500))                    
    except (TypeError, ValueError):
        return Response({"error": "buffer_m must be a number."}, status=status.HTTP_400_BAD_REQUEST)

    if not 0 < buffer_m <= 5000:
        return Response({"error": "buffer_m must be greater than 0 and no more than 5000."}, status=status.HTTP_400_BAD_REQUEST)

    gyms, error = filter_gyms(request)
    if error:
        return error

    gyms = gyms.along_route(route, buffer_m)
    results = GymSerializer(gyms, many=True).data

    return Response({
        "route": route.name,
        "buffer_m": buffer_m,
        "total_found": len(results["features"]),
        "gyms": results,
    })

@api_view(["GET"])
def gym_coverage(request):
    """
    GET /api/gyms/coverage/?radius_m=1000&area=<id>
    'Gym deserts': parts of Dublin (or one Area) with no gym within radius_m metres.
    """
    try:
        radius_m = float(request.query_params.get("radius_m", 1000))
    except (TypeError, ValueError):
        return Response({"error": "radius_m must be a number."}, status=status.HTTP_400_BAD_REQUEST)

    if not 100 <= radius_m <= 5000:
        return Response({"error": "radius_m must be between 100 and 5000."}, status=status.HTTP_400_BAD_REQUEST)

    area = None
    area_param = request.query_params.get("area")
    if area_param:
        try:
            area_id = int(area_param)
        except ValueError:
            return Response({"error": "area must be a whole number."}, status=status.HTTP_400_BAD_REQUEST)
        area = get_object_or_404(Area, pk=area_id)   # 404 if the area doesn't exist

    gyms, error = filter_gyms(request)
    if error:
        return error

    result = gyms.coverage(radius_m, area)
    if result is None:
        return Response({"error": "Not enough gyms to calculate coverage."}, status=status.HTTP_400_BAD_REQUEST)

    return Response({
        "study_area": area.name if area else "All of Dublin",
        "radius_m": radius_m,
        **result,
    })


class VisitListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/visits/  -> the logged-in user's check-ins, newest first
    POST /api/visits/  -> check in at a gym: {"gym_id": 5, "lat": 53.35, "lng": -6.26}
    """
    serializer_class = VisitSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        # Users only ever see their own visits
        return self.request.user.visits.select_related('gym')

    def create(self, request, *args, **kwargs):
        checkin = CheckInSerializer(data=request.data)
        checkin.is_valid(raise_exception=True)   # 400 with field errors if input is invalid
        data = checkin.validated_data

        user_point = Point(data["lng"], data["lat"], srid=4326)
        gym = get_object_or_404(Gym.objects.with_distance(user_point), pk=data["gym_id"])
        distance_m = gym.distance.m

        # Never trust the browser: re-check the distance on the server with PostGIS
        if distance_m > Visit.CHECKIN_RADIUS_M:
            return Response(
                {"error": f"You are {round(distance_m)} m from {gym.name}. "
                          f"Get within {Visit.CHECKIN_RADIUS_M} m to check in."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        recently_visited = request.user.visits.filter(
            gym=gym, visited_at__gte=timezone.now() - Visit.CHECKIN_COOLDOWN
        ).exists()
        if recently_visited:
            return Response(
                {"error": f"You already checked in at {gym.name} in the last hour."},
                status=status.HTTP_409_CONFLICT,
            )

        visit = Visit.objects.create(user=request.user, gym=gym, location=user_point, distance_m=distance_m)
        return Response(VisitSerializer(visit).data, status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def nearby_gym(request):
    """
    GET /api/visits/nearby/?lat=53.35&lng=-6.26
    Geofence check: the closest gym if it is within check-in range, otherwise null.
    """
    parameters, error = parse_search_parameters(request.query_params)
    if error:
        return error

    lat, lng, _ = parameters
    closest = list(Gym.objects.nearest(Point(lng, lat, srid=4326), limit=1))
    gym = closest[0] if closest else None
    in_range = gym is not None and gym.distance.m <= Visit.CHECKIN_RADIUS_M

    return Response({
        "checkin_radius_m": Visit.CHECKIN_RADIUS_M,
        "gym": {"id": gym.id, "name": gym.name, "distance_m": round(gym.distance.m)} if in_range else None,
    })
