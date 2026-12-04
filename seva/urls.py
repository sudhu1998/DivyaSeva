"""
DivyaSeva — URL Configuration (Phase 4).
Routes for public pages, Temple Sevas, Home Poojas, and Sacred Calendar.
"""

from django.urls import path
from django.contrib.auth import views as auth_views
from . import views
from . import portal_views
from . import razorpay_views
from . import whatsapp_views
from . import video_views

urlpatterns = [
    # Health Check (Render / Managed Hosting)
    path("healthz/", views.healthz, name="healthz"),

    # Homepage & Directory
    path("", views.home, name="home"),
    path("services/", views.services, name="services"),

    # Division A: Temple Sevas
    path("sevas/", views.sevas, name="sevas"),
    path("sevas/<int:seva_id>/", views.seva_detail, name="seva_detail"),

    # Division B: Home Poojas
    path("poojas/", views.poojas, name="poojas"),
    path("poojas/<int:pooja_id>/", views.pooja_detail, name="pooja_detail"),

    # Sacred Panchanga Calendar
    path("calendar/", views.calendar, name="calendar"),

    # Informational & Policy Pages
    path("about/", views.about, name="about"),
    path("contact/", views.contact, name="contact"),
    path("privacy-policy/", views.privacy, name="privacy"),
    path("terms/", views.terms, name="terms"),
    path("refund-policy/", views.refund, name="refund"),

    # Customer Authentication & Profile (Phase 5)
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile_view, name="customer_profile"),

    # Password Reset Workflows (Phase 5)
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="auth/password_reset_form.html",
            email_template_name="auth/password_reset_email.html",
            subject_template_name="auth/password_reset_subject.txt",
            success_url="/password-reset/done/"
        ),
        name="password_reset"
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="auth/password_reset_done.html"
        ),
        name="password_reset_done"
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="auth/password_reset_confirm.html",
            success_url="/reset/done/"
        ),
        name="password_reset_confirm"
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="auth/password_reset_complete.html"
        ),
        name="password_reset_complete"
    ),

    # Customer Dashboard & Booking Details (Phase 5)
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("dashboard/booking/<uuid:booking_id>/", views.booking_detail_view, name="booking_detail"),
    path("dashboard/booking/<uuid:booking_id>/cancel/", views.cancel_booking_view, name="cancel_booking"),

    # Multi-step Devotee Booking Engines (Phase 5)
    path("book-seva/", views.book_seva_view, name="book_seva"),
    path("book-seva/<int:seva_id>/", views.book_seva_view, name="book_seva"),
    path("book-pooja/", views.book_pooja_view, name="book_pooja"),
    path("book-pooja/<int:pooja_id>/", views.book_pooja_view, name="book_pooja"),

    # Availability API (Phase 5)
    path("api/temple-availability/", views.api_temple_availability, name="api_temple_availability"),
    path("api/priest-availability/", views.api_priest_availability, name="api_priest_availability"),

    # ==============================================================================
    # PHASE 7: RAZORPAY PAYMENT GATEWAY & WEBHOOKS
    # ==============================================================================
    path("booking/<uuid:booking_id>/checkout/", razorpay_views.checkout_view, name="booking_checkout"),
    path("api/payments/create-order/<uuid:booking_id>/", razorpay_views.api_create_order, name="api_create_order"),
    path("api/payments/verify/", razorpay_views.api_verify_checkout, name="api_verify_checkout"),
    path("api/payments/webhook/", razorpay_views.api_razorpay_webhook, name="api_razorpay_webhook"),
    path("portal/admin/bookings/<uuid:booking_id>/refund/", razorpay_views.admin_refund_booking_action, name="admin_refund_booking"),

    # ==============================================================================
    # PHASE 8: OFFICIAL META WHATSAPP BUSINESS WEBHOOKS & NOTIFICATIONS
    # ==============================================================================
    path("api/webhooks/whatsapp/", whatsapp_views.whatsapp_webhook_view, name="whatsapp_webhook"),
    path("api/notifications/preferences/", whatsapp_views.toggle_whatsapp_consent_view, name="toggle_whatsapp_consent"),

    # ==============================================================================
    # PHASE 6: ADMINISTRATOR OPERATIONS PORTAL
    # ==============================================================================
    path("portal/admin/", portal_views.admin_portal_dashboard, name="admin_portal_dashboard"),
    path("portal/admin/temples/", portal_views.admin_temples_list, name="admin_temples_list"),
    path("portal/admin/temples/create/", portal_views.admin_temple_create, name="admin_temple_create"),
    path("portal/admin/temples/<int:temple_id>/", portal_views.admin_temple_detail, name="admin_temple_detail"),
    path("portal/admin/temples/<int:temple_id>/edit/", portal_views.admin_temple_edit, name="admin_temple_edit"),
    path("portal/admin/temples/<int:temple_id>/sevas/create/", portal_views.admin_temple_seva_create, name="admin_temple_seva_create"),
    path("portal/admin/sevas/<int:seva_id>/edit/", portal_views.admin_temple_seva_edit, name="admin_temple_seva_edit"),
    path("portal/admin/sevas/<int:seva_id>/toggle/", portal_views.admin_temple_seva_toggle, name="admin_temple_seva_toggle"),
    path("portal/admin/sevas/<int:seva_id>/quota/", portal_views.admin_temple_quota_manage, name="admin_temple_quota_manage"),
    path("portal/admin/poojas/", portal_views.admin_home_poojas_list, name="admin_home_poojas_list"),
    path("portal/admin/poojas/create/", portal_views.admin_home_pooja_create, name="admin_home_pooja_create"),
    path("portal/admin/poojas/<int:pooja_id>/", portal_views.admin_home_pooja_detail, name="admin_home_pooja_detail"),
    path("portal/admin/poojas/<int:pooja_id>/edit/", portal_views.admin_home_pooja_edit, name="admin_home_pooja_edit"),
    path("portal/admin/poojas/<int:pooja_id>/toggle/", portal_views.admin_home_pooja_toggle, name="admin_home_pooja_toggle"),
    path("portal/admin/priests/", portal_views.admin_priests_list, name="admin_priests_list"),
    path("portal/admin/priests/onboard/", portal_views.admin_priest_onboard, name="admin_priest_onboard"),
    path("portal/admin/priests/<int:priest_id>/", portal_views.admin_priest_detail, name="admin_priest_detail"),
    path("portal/admin/priests/<int:priest_id>/edit/", portal_views.admin_priest_edit, name="admin_priest_edit"),
    path("portal/admin/assignments/", portal_views.admin_assignments_dashboard, name="admin_assignments_dashboard"),
    path("portal/admin/assignments/assign/<uuid:booking_id>/", portal_views.admin_assign_booking, name="admin_assign_booking"),
    path("portal/admin/temple-operations/", portal_views.admin_temple_operations, name="admin_temple_operations"),
    path("portal/admin/audit-log/", portal_views.admin_audit_log_view, name="admin_audit_log_view"),

    # ==============================================================================
    # PHASE 6: VEDIC PRIEST OPERATIONS PORTAL
    # ==============================================================================
    path("portal/priest/", portal_views.priest_portal_dashboard, name="priest_portal_dashboard"),
    path("portal/priest/assignments/", portal_views.priest_assignments_list, name="priest_assignments_list"),
    path("portal/priest/assignments/<int:assignment_id>/", portal_views.priest_assignment_detail, name="priest_assignment_detail"),
    path("portal/priest/assignments/<int:assignment_id>/accept/", portal_views.priest_accept_assignment_action, name="priest_accept_assignment"),
    path("portal/priest/assignments/<int:assignment_id>/reject/", portal_views.priest_reject_assignment_action, name="priest_reject_assignment"),
    path("portal/priest/assignments/<int:assignment_id>/progress/", portal_views.priest_update_progress_action, name="priest_update_progress"),
    path("portal/priest/availability/", portal_views.priest_availability_manage, name="priest_availability_manage"),
    path("portal/priest/profile/", portal_views.priest_profile_view, name="priest_profile"),

    # ==============================================================================
    # PHASE 9: PRIVATE RITUAL VIDEO STREAMING & MANAGER FULFILMENT
    # ==============================================================================
    path("media/secure/ritual-video/<int:video_id>/", video_views.stream_ritual_video_view, name="stream_ritual_video"),
    path("portal/admin/bookings/<uuid:booking_id>/", portal_views.admin_booking_detail, name="admin_booking_detail"),
    path("portal/admin/bookings/<uuid:booking_id>/cancel/", portal_views.admin_cancel_booking_action, name="admin_cancel_booking"),
    path("portal/admin/bookings/<uuid:booking_id>/complete-ritual/", portal_views.admin_complete_ritual_action, name="admin_complete_ritual"),
    path("portal/admin/bookings/<uuid:booking_id>/upload-video/", portal_views.admin_upload_video_action, name="admin_upload_video"),
    path("portal/admin/videos/<int:video_id>/verify/", portal_views.admin_verify_video_action, name="admin_verify_video"),
    path("portal/admin/videos/<int:video_id>/deliver/", portal_views.admin_deliver_video_action, name="admin_deliver_video"),
    path("portal/admin/videos/<int:video_id>/revoke/", portal_views.admin_revoke_video_action, name="admin_revoke_video"),
    path("portal/admin/prasadam/", portal_views.admin_prasadam_list, name="admin_prasadam_list"),
    path("portal/admin/prasadam/<int:dispatch_id>/update-preparation/", portal_views.admin_update_prasadam_prep_action, name="admin_update_prasadam_prep"),
    path("portal/admin/prasadam/<int:dispatch_id>/dispatch/", portal_views.admin_dispatch_prasadam_action, name="admin_dispatch_prasadam"),
    path("portal/admin/prasadam/<int:dispatch_id>/mark-delivered/", portal_views.admin_mark_prasadam_delivered_action, name="admin_mark_prasadam_delivered"),
    path("portal/admin/prasadam/<int:dispatch_id>/record-exception/", portal_views.admin_record_prasadam_exception_action, name="admin_record_prasadam_exception"),

    # Preserved Legacy Endpoints
    path("nagapanchami/", views.nagapanchami, name="nagapanchami"),
    path("varamahalakshmi/", views.varamahalakshmi, name="varamahalakshmi"),
    path("individual/", views.individual, name="individual"),
    path("family/", views.family, name="family"),
    path("payment/<uuid:booking_id>/", views.payment, name="payment"),
    path("success/<uuid:booking_id>/", views.success, name="success"),
]
