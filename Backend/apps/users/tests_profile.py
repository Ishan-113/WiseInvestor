from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User


class MyProfileIdentityTests(TestCase):
    def test_fetch_and_edit_only_own_identity(self):
        owner = User.objects.create_user(
            email="owner@example.invalid", first_name="Before", is_verified=True,
        )
        other = User.objects.create_user(
            email="other@example.invalid", first_name="Other", is_verified=True,
        )
        client = APIClient()
        client.force_authenticate(owner)
        path = "/api/v1/users/profile/"
        before = client.get(path)
        self.assertEqual(before.status_code, 200)
        self.assertEqual(before.data["data"]["user"]["first_name"], "Before")
        edited = client.patch(path, {
            "first_name": "After", "last_name": "Saved", "mobile": "+919999988888",
            "email": "changed@example.invalid", "is_verified": False,
            "user": {"id": other.pk, "first_name": "Unauthorized"},
            "city": "Pune",
        }, format="json")
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.data["data"]["user"]["first_name"], "After")
        self.assertEqual(edited.data["data"]["user"]["email"], "owner@example.invalid")
        self.assertEqual(edited.data["data"]["city"], "Pune")
        owner.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(owner.mobile, "+919999988888")
        self.assertTrue(owner.is_verified)
        self.assertEqual(other.first_name, "Other")

    def test_invalid_mobile_does_not_partially_update_name(self):
        owner = User.objects.create_user(
            email="invalid@example.invalid", first_name="Before", is_verified=True,
        )
        client = APIClient()
        client.force_authenticate(owner)
        response = client.patch("/api/v1/users/profile/", {
            "first_name": "Not saved", "mobile": "not-a-number",
        }, format="json")
        self.assertEqual(response.status_code, 400)
        owner.refresh_from_db()
        self.assertEqual(owner.first_name, "Before")


class ProfilePhotoValidationTests(SimpleTestCase):
    @staticmethod
    def image_file(fmt="PNG", width=2, height=2, name="fixture.png"):
        from PIL import Image
        buffer = BytesIO()
        Image.new("RGB", (width, height)).save(buffer, format=fmt)
        return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")

    @override_settings(PROFILE_PHOTO_MAX_BYTES=10)
    def test_size_limit_before_content_decode(self):
        from apps.users.serializers import UserProfileSerializer
        serializer = UserProfileSerializer(data={"profile_photo": self.image_file()}, partial=True)
        self.assertFalse(serializer.is_valid(), serializer.errors)
        self.assertIn("file size", str(serializer.errors["profile_photo"]))

    @override_settings(PROFILE_PHOTO_MAX_DIMENSION=3)
    def test_dimension_limit_on_verified_image(self):
        from apps.users.serializers import UserProfileSerializer
        serializer = UserProfileSerializer(
            data={"profile_photo": self.image_file(width=4)}, partial=True
        )
        self.assertFalse(serializer.is_valid(), serializer.errors)
        self.assertIn("dimensions", str(serializer.errors["profile_photo"]))

    def test_image_validation_and_supported_formats_preserved(self):
        from apps.users.serializers import UserProfileSerializer
        for fmt, name in (("PNG", "fixture.png"), ("JPEG", "fixture.jpg"), ("GIF", "fixture.gif")):
            with self.subTest(fmt=fmt):
                serializer = UserProfileSerializer(
                    data={"profile_photo": self.image_file(fmt=fmt, name=name)}, partial=True
                )
                self.assertTrue(serializer.is_valid(), serializer.errors)
        fake = SimpleUploadedFile("bad.png", b"not an image", content_type="image/png")
        serializer = UserProfileSerializer(data={"profile_photo": fake}, partial=True)
        self.assertFalse(serializer.is_valid(), serializer.errors)

    def test_skip_and_clear_existing_photo_preserved(self):
        from apps.users.serializers import UserProfileSerializer
        omitted = UserProfileSerializer(data={}, partial=True)
        self.assertTrue(omitted.is_valid(), omitted.errors)
        self.assertNotIn("profile_photo", omitted.validated_data)
        clear = UserProfileSerializer(data={"profile_photo": None}, partial=True)
        self.assertTrue(clear.is_valid(), clear.errors)
        self.assertIsNone(clear.validated_data["profile_photo"])
