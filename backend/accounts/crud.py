"""Short way to describe a plain list-and-edit module: crud(Model, read=…, write=…)."""
from django.db.models import Q
from rest_framework import serializers

from .api import BaseViewSet


class AutoSerializer(serializers.ModelSerializer):
    """All fields, plus `<field>_name` for linked records and `<field>_label` for choices."""

    def get_fields(self):
        fields = super().get_fields()
        # An upload form that leaves out a yes/no field must keep the default, not turn it off.
        for field in fields.values():
            if isinstance(field, serializers.BooleanField):
                field.default_empty_html = serializers.empty
        return fields

    def to_representation(self, obj):
        data = super().to_representation(obj)
        for field in obj._meta.fields:
            if field.name not in data or field.name == "school":
                continue
            if field.is_relation:
                linked = getattr(obj, field.name)
                data[f"{field.name}_name"] = None if linked is None else getattr(linked, "display_name", None) or str(linked)
            elif field.choices:
                data[f"{field.name}_label"] = getattr(obj, f"get_{field.name}_display")()
        return data


def auto_serializer(model_class, **meta):
    options = {"model": model_class, **({"fields": "__all__"} if "exclude" not in meta else {}), **meta}
    return type(f"{model_class.__name__}Serializer", (AutoSerializer,), {"Meta": type("Meta", (), options)})


def crud(model_class, *, read, write, filters=None, search=(), base=BaseViewSet, queryset=None, unique=(), **extra):
    related = [f.name for f in model_class._meta.fields if f.is_relation]

    class ViewSet(base):
        def get_queryset(self):
            qs = super().get_queryset()
            for word in (self.request.query_params.get("q", "") if search else "").split():
                rule = Q()
                for field in search:
                    rule |= Q(**{f"{field}__icontains": word})
                qs = qs.filter(rule)
            return qs

    ViewSet.__name__ = f"{model_class.__name__}ViewSet"
    ViewSet.queryset = queryset if queryset is not None else model_class.objects.select_related(*related)
    ViewSet.serializer_class = extra.pop("serializer", None) or auto_serializer(model_class)
    ViewSet.read_roles, ViewSet.write_roles = read, write
    ViewSet.filters, ViewSet.unique_fields = filters or {}, unique
    for name, value in extra.items():
        setattr(ViewSet, name, value)
    return ViewSet
