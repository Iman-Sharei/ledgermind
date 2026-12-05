from django.urls import path

from apps.billing.api import views as v

urlpatterns = [
    path("subscription/", v.SubscriptionView.as_view(), name="billing-subscription"),
    path("checkout/", v.CheckoutView.as_view(), name="billing-checkout"),
    path("portal/", v.PortalView.as_view(), name="billing-portal"),
    path("cancel/", v.CancelView.as_view(), name="billing-cancel"),
    path("webhook/", v.BillingWebhookView.as_view(), name="billing-webhook"),
]
