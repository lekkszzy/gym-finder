"""
Attribute filters for gyms, shared by the gym list and every spatial search.

    ?open_24_7=true              only gyms open 24 hours
    ?open_now=true               only gyms open right now (Dublin time)
    ?max_price=40                monthly price of at most 40 euro (gyms with no listed price are left out)
    ?facilities=1&facilities=3   only gyms that have ALL of the chosen facilities

The filters run in the database together with the spatial query, so a search like
"24/7 gyms within 2 km under 40 euro" is a single SQL query.
"""
import django_filters
from django.db.models import F, Q
from django.utils import timezone

from .models import Facility, Gym


class GymFilter(django_filters.FilterSet):
    open_24_7 = django_filters.BooleanFilter(field_name="is_24_hours_open")
    open_now = django_filters.BooleanFilter(method="filter_open_now")
    max_price = django_filters.NumberFilter(field_name="monthly_price", lookup_expr="lte", min_value=0)
    facilities = django_filters.ModelMultipleChoiceFilter(queryset=Facility.objects.all(), conjoined=True)

    class Meta:
        model = Gym
        fields = []

    def filter_open_now(self, queryset, name, value):
        """Gyms open at the current Dublin time, including ones that close after midnight."""
        if not value:
            return queryset
        now = timezone.localtime().time()
        same_day = Q(opening_time__lte=now, closing_time__gt=now)                  # e.g. 06:00-22:00
        overnight = Q(closing_time__lt=F("opening_time")) & (
            Q(opening_time__lte=now) | Q(closing_time__gt=now)                      # e.g. 17:00-02:00
        )
        return queryset.filter(Q(is_24_hours_open=True) | same_day | overnight)
