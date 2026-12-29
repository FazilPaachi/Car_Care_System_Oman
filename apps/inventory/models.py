from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.currency import quantize_money
from apps.core.models import BaseModel


class StockCategory(models.TextChoices):
    OIL = "OIL", "Engine Oil"
    FILTER = "FILTER", "Filter"
    PLUG = "PLUG", "Plug / Washer"
    MATERIAL = "MATERIAL", "Counter Material"
    PART = "PART", "Spare Part"
    CONSUMABLE = "CONSUMABLE", "Consumable"
    OTHER = "OTHER", "Other"


class StockUnit(models.TextChoices):
    PCS = "PCS", "Pieces"
    LTR = "LTR", "Liters"
    BTL = "BTL", "Bottles"
    CAN = "CAN", "Cans"
    SET = "SET", "Sets"
    BOX = "BOX", "Boxes"


class StockMovementType(models.TextChoices):
    RESTOCK = "RESTOCK", "Restock (+)"
    SALE = "SALE", "Sale / Used (-)"
    RETURN = "RETURN", "Return (+)"
    ADJUSTMENT = "ADJUSTMENT", "Count Adjustment"


class StockItem(BaseModel):
    name = models.CharField(max_length=150, db_index=True)
    sku = models.CharField(max_length=50, blank=True, db_index=True)

    category = models.CharField(
        max_length=20,
        choices=StockCategory.choices,
        default=StockCategory.PART,
        db_index=True,
    )

    unit = models.CharField(
        max_length=10,
        choices=StockUnit.choices,
        default=StockUnit.PCS,
    )

    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    reorder_level = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("5.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text="Highlight as Low Stock when quantity is at or below this level.",
    )

    cost_price = models.DecimalField(
        max_digits=11,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    selling_price = models.DecimalField(
        max_digits=11,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    supplier_name = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["category", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "name"],
                name="unique_stock_item_per_category",
            )
        ]

    @property
    def is_low_stock(self):
        return self.quantity <= self.reorder_level

    @property
    def stock_value(self):
        return quantize_money(self.quantity * self.cost_price)

    def __str__(self):
        return f"{self.name} ({self.quantity} {self.unit})"


class StockMovement(BaseModel):
    stock_item = models.ForeignKey(
        StockItem,
        on_delete=models.CASCADE,
        related_name="movements",
    )

    movement_type = models.CharField(
        max_length=15,
        choices=StockMovementType.choices,
        db_index=True,
    )

    quantity_change = models.DecimalField(max_digits=12, decimal_places=3)
    balance_after = models.DecimalField(max_digits=12, decimal_places=3)
    reference = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=255, blank=True)

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.stock_item.name}: {self.quantity_change:+} ({self.movement_type})"
