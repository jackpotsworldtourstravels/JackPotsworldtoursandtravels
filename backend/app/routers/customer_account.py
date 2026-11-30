"""Customer Account Center — ``/api/customer/{payments,wishlist,notifications,
reviews,support-tickets}``.

Fixes four tabs in index.html's Account Center that have called a
non-existent or wrong-portal endpoint since before this router existed
(``/api/payments/history``, ``/api/wishlist``, ``/api/notifications``,
``/api/reviews/mine``, ``/api/support-tickets`` — see migration 0054). My
Bookings needed no new route; it now calls the real
``GET /api/customer/bookings`` from 0053 directly.

Every route resolves the caller via ``Depends(get_current_customer)`` — there
is no customer id anywhere in a path or a body, so there is nothing for one
customer to change to reach another's rows.

Reviews has one route with no auth at all: ``GET /reviews`` (by item), which
is what a product page shows a visitor before they sign in — the same
"catalogue is public, the booking is not" split ``customer_bookings.py``
already draws for seat maps and add-ons.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.customer_deps import get_current_customer
from app.database.session import get_db
from app.models_customer import Customer
from app.schemas.customer_account import (
    NotificationPreferencesResponse,
    NotificationPreferencesUpdate,
    NotificationResponse,
    PaymentHistoryPage,
    ReviewCreate,
    ReviewResponse,
    ReviewSummaryResponse,
    ReviewUpdate,
    SupportMessageCreate,
    SupportMessageResponse,
    SupportTicketCreate,
    SupportTicketResponse,
    WishlistCreate,
    WishlistNoteUpdate,
    WishlistResponse,
)
from app.services import customer_account_service as acct
from app.services import customer_notification_preferences_service as notif_prefs

router = APIRouter(prefix="/api/customer", tags=["customer-account"])


# ---------------------------------------------------------------------------
# Payment history
# ---------------------------------------------------------------------------
@router.get(
    "/payments/history",
    response_model=PaymentHistoryPage,
    summary="My payment history",
    description="Requires a customer session. Every payment attempt across this "
                "customer's **flight, hotel and package** bookings, newest first, "
                "each row tagged with its `service_type`. Paginated: `page` (1-based) "
                "and `page_size` (1–100, default 20); `total` is the full count so a "
                "pager needs no second request. Scoped to the signed-in customer — "
                "no customer id is read from the request, so one customer can never "
                "see another's payments.",
)
def payment_history(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
    page: int = Query(1, ge=1, description="1-based page number."),
    page_size: int = Query(
        acct.PAYMENT_PAGE_SIZE_DEFAULT,
        ge=1,
        le=acct.PAYMENT_PAGE_SIZE_MAX,
        description="Rows per page (1–100).",
    ),
):
    return acct.list_payments_for_customer(db, customer, page=page, page_size=page_size)


# ---------------------------------------------------------------------------
# Wishlist
# ---------------------------------------------------------------------------
@router.get("/wishlist", response_model=list[WishlistResponse], summary="My wishlist")
def get_wishlist(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return acct.list_wishlist(db, customer)


@router.post(
    "/wishlist", response_model=WishlistResponse, status_code=status.HTTP_201_CREATED,
    summary="Save an item to the wishlist",
)
def post_wishlist(
    payload: WishlistCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.add_wishlist_item(
        db, customer, payload.item_type, payload.item_id, note=payload.note,
    )
    db.commit()
    db.refresh(row)
    return row


@router.patch(
    "/wishlist/{wishlist_id}", response_model=WishlistResponse,
    summary="Set or clear the note on a saved item",
    responses={404: {"description": "Not on this customer's wishlist."}},
)
def patch_wishlist_note(
    wishlist_id: int,
    payload: WishlistNoteUpdate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.update_wishlist_note(db, customer, wishlist_id, payload.note)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wishlist item not found.")
    db.commit()
    db.refresh(row)
    return row


@router.delete(
    "/wishlist/{wishlist_id}", status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a saved item",
    responses={404: {"description": "Not on this customer's wishlist."}},
)
def delete_wishlist(
    wishlist_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.get_owned_wishlist_item(db, customer, wishlist_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Wishlist item not found.")
    acct.remove_wishlist_item(db, row)
    db.commit()


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
@router.get("/notifications", response_model=list[NotificationResponse], summary="My notifications")
def get_notifications(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return acct.list_notifications(db, customer)


@router.get("/notifications/unread-count", summary="How many notifications are unread")
def get_unread_notification_count(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return {"unread": acct.unread_notification_count(db, customer)}


@router.get(
    "/notifications/preferences",
    response_model=NotificationPreferencesResponse,
    summary="My email/SMS notification preferences",
)
def get_notification_preferences(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    # A pure read: a customer with no row is served the defaults (booking on,
    # promotional off) without a write.
    return NotificationPreferencesResponse(**notif_prefs.get(db, customer))


@router.put(
    "/notifications/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Update my email/SMS notification preferences",
)
def put_notification_preferences(
    payload: NotificationPreferencesUpdate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    # Scoped to the caller: the row is keyed by their own id, so one customer can
    # never read or change another's preferences. In-app notifications are not
    # governed here and stay on.
    updated = notif_prefs.update(db, customer, payload.model_dump(exclude_unset=True))
    db.commit()
    return NotificationPreferencesResponse(**updated)


@router.patch(
    "/notifications/read-all", status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark every notification read",
)
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    acct.mark_all_read(db, customer)
    db.commit()


@router.delete(
    "/notifications/read", status_code=status.HTTP_204_NO_CONTENT,
    summary="Clear every read notification",
)
def clear_read_notifications(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    acct.clear_read(db, customer)
    db.commit()


@router.patch(
    "/notifications/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark one notification read",
    responses={404: {"description": "Not this customer's notification."}},
)
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.get_owned_notification(db, customer, notification_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    acct.mark_read(db, row)
    db.commit()


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------
@router.get(
    "/reviews", response_model=list[ReviewResponse],
    summary="Reviews for one catalogue item (public)",
    description="Approved reviews only, newest first. ``limit``/``offset`` page "
                "the list; omit them for the full list (unchanged default).",
)
def get_item_reviews(
    item_type: str = Query(..., pattern="^(flight|hotel|cruise|package)$"),
    item_id: int = Query(...),
    limit: int | None = Query(default=None, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return acct.list_reviews_for_item(db, item_type, item_id, limit=limit, offset=offset)


@router.get(
    "/reviews/summary", response_model=ReviewSummaryResponse,
    summary="Approved-review aggregate for one catalogue item (public)",
    description="The real count, average (1 decimal) and 1–5 star distribution "
                "from APPROVED reviews only. average is null when there are none.",
)
def get_item_review_summary(
    item_type: str = Query(..., pattern="^(flight|hotel|cruise|package)$"),
    item_id: int = Query(...),
    db: Session = Depends(get_db),
):
    return acct.review_summary_for_item(db, item_type, item_id)


@router.get("/reviews/mine", response_model=list[ReviewResponse], summary="My reviews")
def get_my_reviews(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return acct.list_reviews_for_customer(db, customer)


@router.post(
    "/reviews", response_model=ReviewResponse, status_code=status.HTTP_201_CREATED,
    summary="Write (or update) a review",
    description="One review per customer per item — posting again on the same "
                "item updates it rather than creating a second one.",
)
def post_review(
    payload: ReviewCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    # Issue #19: a review requires proof the customer actually used the thing —
    # an owned booking for this item that reached COMPLETED. Editing an existing
    # review goes through PUT /reviews/{id}; this create path stays gated.
    if not acct.has_completed_booking_for(db, customer, payload.item_type, payload.item_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can review this only after a completed booking for it.",
        )
    row = acct.upsert_review(db, customer, payload.item_type, payload.item_id, payload.rating, payload.comment)
    db.commit()
    db.refresh(row)
    return ReviewResponse(
        id=row.customer_review_id, user_id=customer.customer_id, user_name=customer.full_name,
        item_type=row.item_type, item_id=row.item_id, rating=row.rating,
        comment=row.comment, created_at=row.created_at,
        status=row.status, admin_reply=row.admin_reply,
    )


@router.put(
    "/reviews/{review_id}", response_model=ReviewResponse,
    summary="Edit my review",
    responses={404: {"description": "Not this customer's review."}},
)
def put_review(
    review_id: int,
    payload: ReviewUpdate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.get_owned_review(db, customer, review_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found.")
    row = acct.update_review(db, row, payload.rating, payload.comment)
    db.commit()
    db.refresh(row)
    return ReviewResponse(
        id=row.customer_review_id, user_id=customer.customer_id, user_name=customer.full_name,
        item_type=row.item_type, item_id=row.item_id, rating=row.rating,
        comment=row.comment, created_at=row.created_at,
        status=row.status, admin_reply=row.admin_reply,
    )


@router.delete(
    "/reviews/{review_id}", status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete my review",
    responses={404: {"description": "Not this customer's review."}},
)
def delete_review(
    review_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.get_owned_review(db, customer, review_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found.")
    acct.delete_review(db, row)
    db.commit()


# ---------------------------------------------------------------------------
# Support tickets
# ---------------------------------------------------------------------------
@router.get("/support-tickets", response_model=list[SupportTicketResponse], summary="My support tickets")
def get_support_tickets(
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    return acct.list_tickets(db, customer)


@router.post(
    "/support-tickets", response_model=SupportTicketResponse, status_code=status.HTTP_201_CREATED,
    summary="Raise a support ticket",
)
def post_support_ticket(
    payload: SupportTicketCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.create_ticket(db, customer, payload.subject, payload.description, payload.priority)
    db.commit()
    db.refresh(row)
    return row


@router.get(
    "/support-tickets/{ticket_id}", response_model=SupportTicketResponse,
    summary="One ticket, with its thread",
    responses={404: {"description": "Not this customer's ticket."}},
)
def get_support_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    row = acct.get_owned_ticket(db, customer, ticket_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")
    return row


@router.post(
    "/support-tickets/{ticket_id}/messages", response_model=SupportMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Reply on a ticket",
    responses={404: {"description": "Not this customer's ticket."}},
)
def post_support_message(
    ticket_id: int,
    payload: SupportMessageCreate,
    db: Session = Depends(get_db),
    customer: Customer = Depends(get_current_customer),
):
    ticket = acct.get_owned_ticket(db, customer, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found.")
    row = acct.add_ticket_message(db, ticket, customer, payload.message)
    db.commit()
    db.refresh(row)
    return row
