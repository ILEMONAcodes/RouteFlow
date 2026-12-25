"""Pure money math for RouteFlow. Integer kobo everywhere, never floats.

Model (T = total, C = commission, E = courier earning, G = goods cash):
- T = price_estimate_kobo + service_fee_kobo.
- C = commission_bps applied to the estimate only (service fee excluded;
  the service fee is platform revenue), rounded half up to nearest kobo.
- E = T - C.
- Card/transfer: Paystack collects T; on delivered the courier ledger
  gets +E. The platform implicitly retains C + service fee.
- Cash on delivery: the rider collects T (fee) + G (goods cash for the
  sender/shop). On delivered the ledger gets +E and -(T+G), a net of
  -(C+G): exactly what the rider owes the platform/shop.
- Wallet balance is the sum of ledger entries. Positive means the
  platform owes the user; negative means the rider owes and must remit.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.models import Delivery, Payment, PaymentMethod, PaymentStatus


def commission_kobo(price_estimate_kobo: int, commission_bps: int) -> int:
    """Commission on the estimate, basis points, half-up to nearest kobo."""
    if price_estimate_kobo <= 0 or commission_bps <= 0:
        return 0
    return (price_estimate_kobo * commission_bps + 5000) // 10000


@dataclass(frozen=True)
class Settlement:
    total_kobo: int
    commission_kobo: int
    earning_kobo: int
    cod_amount_kobo: int
    cash_collected_kobo: int


def settlement_for(delivery: Delivery, commission_bps: int) -> Settlement:
    total = delivery.price_estimate_kobo + delivery.service_fee_kobo
    commission = commission_kobo(delivery.price_estimate_kobo, commission_bps)
    goods = delivery.cod_amount_kobo or 0
    is_cod = delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY
    return Settlement(
        total_kobo=total,
        commission_kobo=commission,
        earning_kobo=total - commission,
        cod_amount_kobo=goods if is_cod else 0,
        cash_collected_kobo=(total + goods) if is_cod else 0,
    )


def cash_to_collect_kobo(delivery: Delivery) -> int:
    """Total cash the rider handles on a COD job: fee T plus goods G.

    Who pays only changes when/where the fee is collected (sender at
    pickup, receiver at the door); the goods cash G always comes from
    the receiver for the sender/shop.
    """
    if delivery.payment_method != PaymentMethod.CASH_ON_DELIVERY:
        return 0
    total = delivery.price_estimate_kobo + delivery.service_fee_kobo
    return total + (delivery.cod_amount_kobo or 0)


def payment_status_for(delivery: Delivery, payments: Iterable[Payment]) -> str:
    """UI-facing payment state for a delivery.

    One of: unpaid, processing, paid, refund_pending, refunded, failed,
    cod_due, cod_settled.
    """
    rows = list(payments)
    statuses = {p.status for p in rows}
    if delivery.payment_method == PaymentMethod.CASH_ON_DELIVERY:
        settled = any(
            p.status == PaymentStatus.SUCCESS and p.provider.value == "cash"
            for p in rows
        )
        if settled or delivery.status.value == "delivered":
            result = "cod_settled"
        elif delivery.status.value in ("cancelled", "expired", "failed"):
            result = "failed"
        else:
            result = "cod_due"
        return result

    # A refund state on the successful payment wins over "paid".
    if PaymentStatus.REFUNDED in statuses:
        result = "refunded"
    elif PaymentStatus.REFUND_PENDING in statuses:
        result = "refund_pending"
    elif PaymentStatus.SUCCESS in statuses:
        result = "paid"
    elif statuses & {PaymentStatus.PENDING, PaymentStatus.PROCESSING}:
        result = "processing"
    elif rows:
        result = "failed"
    else:
        result = "unpaid"
    return result


def format_naira(kobo: int) -> str:
    sign = "-" if kobo < 0 else ""
    naira, remainder = divmod(abs(kobo), 100)
    if remainder:
        return f"{sign}₦{naira:,}.{remainder:02d}"
    return f"{sign}₦{naira:,}"
