from django.shortcuts import render, redirect, get_object_or_404
from .models import Package, Booking


def home(request):
    return render(request, "home.html")


def poojas(request):
    return render(request, "poojas.html")


def nagapanchami(request):
    return render(request, "nagapanchami.html")


def individual(request):

    packages = Package.objects.all()

    if request.method == "POST":

        package_id = request.POST.get("package")

        package = get_object_or_404(
            Package,
            id=package_id
        )

        booking = Booking.objects.create(
            full_name=request.POST.get("full_name"),
            gotra=request.POST.get("gotra"),
            nakshatra=request.POST.get("nakshatra"),
            rashi=request.POST.get("rashi"),
            mobile=request.POST.get("mobile"),
            email=request.POST.get("email"),
            address=request.POST.get("address"),
            package=package,
            amount=package.price
        )

        return redirect(
            "payment",
            booking_id=booking.booking_id
        )

    return render(
        request,
        "individual.html",
        {
            "packages": packages
        }
    )


def family(request):
    return render(request, "family.html")


def payment(request, booking_id):

    booking = get_object_or_404(
        Booking,
        booking_id=booking_id
    )

    if request.method == "POST":

        booking.payment_status = "PAID"
        booking.save()

        return redirect(
            "success",
            booking_id=booking.booking_id
        )

    return render(
        request,
        "payment.html",
        {
            "booking": booking
        }
    )


def success(request, booking_id):

    booking = get_object_or_404(
        Booking,
        booking_id=booking_id
    )

    return render(
        request,
        "success.html",
        {
            "booking": booking
        }
    )