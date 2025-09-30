# organizations/models.py
from django.db import models
from device.models import Product, AlertRule   


# ──────────────────────────────────────────────────────────────────────────────
# BaseModel (clase abstracta)
# ──────────────────────────────────────────────────────────────────────────────
class BaseModel(models.Model):
    """
    Clase base con campos comunes:
      - status: estado lógico del registro (Active/InActive)
      - created_at / updated_at: trazabilidad temporal
      - deleted_at: borrado lógico (no elimina físicamente el registro)

    Nota:
      - "abstract = True" en Meta: NO crea una tabla propia; sus campos
        se heredan en las subclases.
    """
    STATUS_CHOICES = [
        ("ACTIVE", "Activo"),
        ("INACTIVE", "Inactivo"),
    ]

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,        # limita los valores permitidos en el admin y forms
        default="ACTIVE",
        help_text="Estado lógico del registro."
    )
    created_at = models.DateTimeField(
        auto_now_add=True,             # se asigna solo al crear
        help_text="Fecha/hora de creación (solo se setea una vez)."
    )
    updated_at = models.DateTimeField(
        auto_now=True,                 # se actualiza en cada save()
        help_text="Fecha/hora de última actualización."
    )
    deleted_at = models.DateTimeField(
        null=True, blank=True,         # permite null/blank para borrado lógico
        help_text="Marca de borrado lógico; no elimina físicamente el registro."
    )

    class Meta:
        abstract = True                # importante: evita tabla de BaseModel


class Organization(models.Model):
    name = models.CharField(max_length=120, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.name


# ──────────────────────────────────────────────────────────────────────────────
# Datos por organización (tenant): Zone, Device, Measurement, AlertEvent
# ──────────────────────────────────────────────────────────────────────────────
class Zone(BaseModel):
    """
    Zona física dentro de una Organization (cliente).
    """
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,       # PROTECT: para no dejar zonas "huérfanas"
        related_name="zones",
        help_text="Organización (cliente) propietaria de la zona."
    )
    name = models.CharField(max_length=120)

    class Meta:
        db_table = "zone"

        # unique_together: asegura que dentro de una misma organización
        # no se repita el nombre de la zona (pero sí puede repetirse en otra org).
        unique_together = [("organization", "name")]

        # ordering múltiple: 1º por organización (id), 2º por nombre de zona
        ordering = ["organization_id", "name"]

        verbose_name = "Zone"
        verbose_name_plural = "Zones"

    def __str__(self):
        return f"{self.name} @ {self.organization.name}"


class Device(BaseModel):
    """
    Dispositivo instalado en una Organization, ubicado en una Zone
    y basado en un Product del catálogo.
    """
    organization = models.ForeignKey(
        Organization,
        on_delete=models.PROTECT,       # PROTECT: no borrar org si hay devices
        related_name="devices",
        help_text="Organización (cliente) dueña del dispositivo."
    )
    zone = models.ForeignKey(
        Zone,
        on_delete=models.PROTECT,       # PROTECT: no borrar zone si hay devices
        related_name="devices",
        help_text="Zona donde está instalado el dispositivo."
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,       # PROTECT: el device depende del product (catálogo)
        related_name="devices",
        help_text="Producto del que deriva este dispositivo concreto."
    )

    name = models.CharField(max_length=160, help_text="Nombre legible único dentro de la organización.")
    max_power_w = models.PositiveIntegerField(help_text="Potencia máxima (W) para validaciones/reportes.")
    image = models.ImageField(
        upload_to="devices/",           # ruta base en el almacenamiento configurado (MEDIA_ROOT)
        null=True, blank=True,
        help_text="Imagen opcional del dispositivo."
    )
    serial_number = models.CharField(max_length=120, blank=True, help_text="N° de serie (opcional).")

    class Meta:
        db_table = "device"

        # Índices prácticos para listar/filtrar por org, zona o producto
        indexes = [
            models.Index(fields=["organization", "name"]),
            models.Index(fields=["zone"]),
            models.Index(fields=["product"]),
        ]

        # Unicidad compuesta: evita repetir "name" de dispositivo dentro de la misma org.
        unique_together = [("organization", "name")]

        verbose_name = "Device"
        verbose_name_plural = "Devices"

    def __str__(self):
        return f"{self.name} @ {self.organization.name}"


class Measurement(BaseModel):
    """
    Serie temporal de mediciones de un Device.
    - Un Device tiene muchas Measurement (1:N).
    - Opcionalmente, una Measurement puede quedar asociada a una AlertRule
      que fue gatillada por sus valores.
    """
    device = models.ForeignKey(
        Device,
        on_delete=models.CASCADE,       # CASCADE: si se borra el device, se borran sus mediciones
        related_name="measurements",
        help_text="Dispositivo al que pertenece la medición."
    )
    measured_at = models.DateTimeField(
        auto_now_add=True,              # fecha/hora cuando se creó el registro
        help_text="Momento en que se registró la medición."
    )
    # Si capturas energía acumulada, kWh tiene sentido. Si capturas potencia instantánea, usar power_w.
    energy_kwh = models.FloatField(help_text="Energía medida (kWh).")

    triggered_alert = models.ForeignKey(
        AlertRule,
        on_delete=models.SET_NULL,      # SET_NULL: si borran la regla, la medición queda sin alerta
        null=True, blank=True,
        related_name="triggered_measurements",
        help_text="Regla de alerta que coincidió con esta medición (si aplica)."
    )

    class Meta:
        db_table = "measurement"
        indexes = [
            # Índice compuesto: útil para series temporales por dispositivo
            models.Index(fields=["device", "measured_at"]),
            models.Index(fields=["triggered_alert"]),
        ]
        ordering = ["-measured_at"]     # más reciente primero (opcional, para listados)

        verbose_name = "Measurement"
        verbose_name_plural = "Measurements"

    def __str__(self):
        return f"{self.device} - {self.energy_kwh} kWh @ {self.measured_at:%Y-%m-%d %H:%M}"


class AlertEvent(BaseModel):
    """
    (Opcional) Bitácora de eventos de alerta emitidos.
    Útil si quieres una tabla separada de Measurement con el historial de alertas.
    """
    device = models.ForeignKey(
        Device,
        on_delete=models.CASCADE,       # si el device se borra, sus eventos se borran
        related_name="alert_events",
        help_text="Dispositivo donde ocurrió la alerta."
    )
    alert_rule = models.ForeignKey(
        AlertRule,
        on_delete=models.PROTECT,       # no permitimos borrar reglas con eventos históricos
        related_name="alert_events",
        help_text="Regla de alerta que se disparó."
    )
    occurred_at = models.DateTimeField(
        auto_now_add=True,
        help_text="Momento en que se generó el evento de alerta."
    )
    message = models.CharField(
        max_length=240,
        blank=True,
        help_text="Mensaje adicional (opcional)."
    )

    class Meta:
        db_table = "alert_event"
        indexes = [
            models.Index(fields=["device", "occurred_at"]),
            models.Index(fields=["alert_rule"]),
        ]
        ordering = ["-occurred_at"]

        verbose_name = "Alert Event"
        verbose_name_plural = "Alert Events"

    def __str__(self):
        return f"[{self.alert_rule.severity}] {self.alert_rule.name} @ {self.device}"
