import os
import tempfile

from django.test import override_settings
from ninja.files import UploadedFile as NinjaUploadedFile

from django.core.files.uploadedfile import SimpleUploadedFile

from workspaces import models
from workspaces.tests.utils import ApiTestCase, make_user, make_workspace

OWNER = "owner-kc-id"
OTHER = "other-kc-id"


def png(name="picture.png"):
    return SimpleUploadedFile(name, b"\x89PNG\r\n\x1a\n fake", content_type="image/png")


class ImageApiTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)

        self.owner = make_user(OWNER)
        self.other = make_user(OTHER)
        self.workspace = make_workspace(user_id=OWNER)

    def test_thumbnail_is_stored_under_the_workspace_id(self):
        response = self.client_api.post(
            f"/workspace/{self.workspace.id}/thumbnail",
            FILES={"thumbNail": png()},
            user=self.owner,
            headers={"Authorization": "Bearer test-token"},
        )
        self.assertEqual(response.status_code, 200)

        self.workspace.refresh_from_db()
        # The path stored in the database is what the portal requests from the
        # app root, so it must stay relative to MEDIA_ROOT.
        self.assertEqual(
            self.workspace.thumbnail, f"workspaces/{self.workspace.id}/thumbnail.png"
        )
        self.assertTrue(os.path.exists(os.path.join(self.media, self.workspace.thumbnail)))

    def test_thumbnail_requires_ownership(self):
        response = self.client_api.post(
            f"/workspace/{self.workspace.id}/thumbnail",
            FILES={"thumbNail": png()},
            user=self.other,
            headers={"Authorization": "Bearer test-token"},
        )
        self.assertEqual(response.status_code, 401)

    def test_gallery_image_is_added(self):
        # This endpoint raised a TypeError (500) in the Flask app.
        response = self.client_api.post(
            f"/workspace/{self.workspace.id}/gallery",
            FILES={"image": png("photo.png")},
            user=self.owner,
            headers={"Authorization": "Bearer test-token"},
        )
        self.assertEqual(response.status_code, 200)

        image = models.WorkspaceImage.objects.get()
        self.assertEqual(image.image, f"workspaces/{self.workspace.id}/photo.png")
        self.assertTrue(os.path.exists(os.path.join(self.media, image.image)))

    def test_gallery_image_is_deleted_with_its_file(self):
        self.client_api.post(
            f"/workspace/{self.workspace.id}/gallery",
            FILES={"image": png("photo.png")},
            user=self.owner,
            headers={"Authorization": "Bearer test-token"},
        )
        image = models.WorkspaceImage.objects.get()
        path = os.path.join(self.media, image.image)

        response = self.delete(
            f"/workspace/{self.workspace.id}/gallery/{image.id}", user=self.owner
        )
        # Deletes answer 204, as connexion did for the Flask handlers.
        self.assertEqual(response.status_code, 204)
        self.assertFalse(models.WorkspaceImage.objects.exists())
        self.assertFalse(os.path.exists(path))

    def test_deleting_an_image_of_another_workspace_is_rejected(self):
        other_workspace = make_workspace(user_id=OWNER, name="Other")
        image = models.WorkspaceImage.objects.create(
            image="workspaces/x/y.png", workspace=other_workspace
        )
        response = self.delete(
            f"/workspace/{self.workspace.id}/gallery/{image.id}", user=self.owner
        )
        self.assertEqual(response.status_code, 400)
