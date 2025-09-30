# apps/devices/models.py

from django.db import models
from organizations.models import Organization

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

# ──────────────────────────────────────────────────────────────────────────────
# Datos maestros (globales, administrados por EcoEnergy)
# ──────────────────────────────────────────────────────────────────────────────
class Category(BaseModel):
    """
    Categoría de productos (ej.: HVAC, Lighting, Computers).
    - "unique=True" en name para no duplicar categorías.
    """
    name = models.CharField(max_length=120, unique=True)

    class Meta:
        # db_table: cambia el nombre de la tabla en la BD (por defecto sería "devices_category"
        # si la app se llama "devices"). Aquí lo forzamos a "category".
        db_table = "category"

        # ordering: orden por defecto en consultas como Category.objects.all().
        # Si no se indica, Django no impone un orden.
        ordering = ["name"]

        # verbose_name, verbose_name_plural: nombres legibles en el admin (opcional)
        verbose_name = "Category"
        verbose_name_plural = "Categories"

    def __str__(self):
        return self.name


class Product(BaseModel):
    """
    Catálogo de productos. Un Product puede ser "plantilla" para muchos Device.
    """
    name = models.CharField(max_length=160)
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,              # PROTECT: evita borrar Category si hay Products asociados
        related_name="products",               # "category.products.all()" devuelve todos los productos de esta categoría
        help_text="Categoría del producto."
    )
    sku = models.CharField(
        max_length=80,
        unique=True,                           # evita SKU repetidos
        help_text="Código único de inventario (SKU)."
    )
    manufacturer = models.CharField(max_length=120, blank=True)
    model_name = models.CharField(max_length=120, blank=True)
    description = models.TextField(blank=True)

    # Especificaciones opcionales útiles para reportes o validaciones
    nominal_voltage_v = models.FloatField(null=True, blank=True)
    max_current_a = models.FloatField(null=True, blank=True)
    standby_power_w = models.FloatField(null=True, blank=True)

    class Meta:
        db_table = "product"

        # indexes: crea índices en BD para acelerar búsquedas/filtrados en estas columnas
        # Ej.: Product.objects.filter(name__icontains="fan") o sku exacto
        indexes = [
            models.Index(fields=["name"]),
            models.Index(fields=["sku"]),
        ]

        verbose_name = "Product"
        verbose_name_plural = "Products"

    def __str__(self):
        return f"{self.name} ({self.sku})"

class AlertRule(BaseModel):
    """
    Regla de alerta (nombre + severidad + unidad).
    Puede tener umbrales por defecto, pero pueden ser sobrescritos por producto.
    """
    class Severity(models.TextChoices):
        CRITICAL = "CRITICAL", "Critical"
        HIGH     = "HIGH",     "High"
        MEDIUM   = "MEDIUM",   "Medium"
        LOW      = "LOW",      "Low"

    name = models.CharField(max_length=140)
    severity = models.CharField(
        max_length=10,
        choices=Severity.choices,
        default=Severity.MEDIUM,
        help_text="Nivel de severidad de la alerta."
    )
    unit = models.CharField(
        max_length=32,
        default="kWh",
        help_text="Unidad por defecto (kWh, W, A, etc.)."
    )

    # Umbrales por defecto (opcionales). Sirven como fallback si el producto no define override.
    default_min_threshold = models.FloatField(null=True, blank=True, help_text="Umbral mínimo por defecto.")
    default_max_threshold = models.FloatField(null=True, blank=True, help_text="Umbral máximo por defecto.")

    # Relación N:M *con datos extra* en la tabla intermedia ProductAlertRule.
    # OJO: cuando usamos through=, Django NO crea la tabla automática; usamos la nuestra.
    products = models.ManyToManyField(
        "Product",
        through="ProductAlertRule",      # ← Aquí está la “join table” explícita
        related_name="alert_rules",
        blank=True,
        help_text="Productos a los que aplica esta regla (relación N:M con umbrales por producto)."
    )

    class Meta:
        db_table = "alert_rule"
        indexes = [
            models.Index(fields=["severity"]),
            models.Index(fields=["name"]),
        ]
        constraints = [
            # Si ambos defaults existen, exigimos min <= max (en caso contrario el check pasa)
            models.CheckConstraint(
                check=Q(default_min_threshold__isnull=True) |
                      Q(default_max_threshold__isnull=True) |
                      Q(default_min_threshold__lte=F('default_max_threshold')),
                name="alert_rule_default_min_lte_max",
            )
        ]
        unique_together = [("name", "severity")]  # simple para enseñar
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} [{self.severity}]"

    # Helper: obtener el par (min, max) efectivo para un producto dado
    def effective_thresholds_for(self, product):
        """
        Retorna (min, max) usando override de ProductAlertRule si existe;
        si no, usa los defaults de la regla.
        """
        par = getattr(self, "_par_cache", None)
        if par and par.get("product_id") == product.id and par.get("alert_rule_id") == self.id:
            return par["min"], par["max"]

        link = ProductAlertRule.objects.filter(product=product, alert_rule=self).first()
        if link and link.min_threshold is not None and link.max_threshold is not None:
            # Cache sencillo para ahorrar un query si lo llaman varias veces
            self._par_cache = {
                "product_id": product.id,
                "alert_rule_id": self.id,
                "min": link.min_threshold,
                "max": link.max_threshold,
            }
            return link.min_threshold, link.max_threshold
        return self.default_min_threshold, self.default_max_threshold

class ProductAlertRule(BaseModel):
    """
    Tabla intermedia (join table) para la relación N:M entre Product y AlertRule,
    que además guarda datos adicionales: umbrales específicos por producto.

    Esto es exactamente tu idea de 'alerta_producto'.
    """
    product = models.ForeignKey(
        "Product",
        on_delete=models.CASCADE,        # Si se borra el producto, caen sus enlaces
        related_name="product_alert_links",
        help_text="Producto al que se aplica la alerta con umbrales específicos."
    )
    alert_rule = models.ForeignKey(
        AlertRule,
        on_delete=models.CASCADE,        # Si se borra la regla, caen sus enlaces
        related_name="product_alert_links",
        help_text="Regla de alerta aplicada a este producto."
    )
    # Overrides por producto (si no quieres override, deja null y usará los defaults de AlertRule)
    min_threshold = models.FloatField(null=True, blank=True, help_text="Umbral mínimo (override).")
    max_threshold = models.FloatField(null=True, blank=True, help_text="Umbral máximo (override).")
    # Si te sirve, también puedes permitir override de unidad:
    unit_override = models.CharField(max_length=32, null=True, blank=True, help_text="Unidad específica (opcional).")

    class Meta:
        db_table = "product_alert_rule"
        # Un producto no debería tener la misma regla repetida:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "alert_rule"],
                name="uix_product_alert_unique"
            ),
            # Si ambos overrides existen, exigimos min <= max
            models.CheckConstraint(
                check=Q(min_threshold__isnull=True) |
                      Q(max_threshold__isnull=True) |
                      Q(min_threshold__lte=F('max_threshold')),
                name="par_min_lte_max",
            ),
        ]
        indexes = [
            models.Index(fields=["product"]),
            models.Index(fields=["alert_rule"]),
            models.Index(fields=["product", "alert_rule"]),  # útil para búsquedas directas
        ]
        ordering = ["product_id", "alert_rule_id"]

    def __str__(self):
        return f"{self.product.name} ⟷ {self.alert_rule.name}"