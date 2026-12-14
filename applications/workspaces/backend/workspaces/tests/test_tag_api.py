from workspaces import models
from workspaces.tests.utils import ADMIN_KC_ID, ApiTestCase, make_user

USER = "user-kc-id"


class TagApiTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(USER)
        models.Tag.objects.create(tag="Tag 1")
        models.Tag.objects.create(tag="Tag 2")

    def test_listing_is_public(self):
        response = self.get("/tag")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["pagination"]["total"], 2)
        self.assertEqual(sorted(t["tag"] for t in body["tags"]), ["Tag 1", "Tag 2"])

    def test_search_by_name(self):
        response = self.get("/tag", q="tag__like=%Tag 1%")
        self.assertEqual([t["tag"] for t in response.json()["tags"]], ["Tag 1"])

    def test_read_is_public(self):
        tag = models.Tag.objects.first()
        self.assertEqual(self.get(f"/tag/{tag.id}").status_code, 200)

    def test_missing_tag_is_a_404(self):
        self.assertEqual(self.get("/tag/999").status_code, 404)

    def test_writes_require_authentication(self):
        self.assertEqual(self.post("/tag", json={"tag": "New"}).status_code, 401)
        response = self.post("/tag", json={"tag": "New"}, user=self.user)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["tag"], "New")

    def test_delete(self):
        tag = models.Tag.objects.first()
        self.assertEqual(self.delete(f"/tag/{tag.id}", user=self.user).status_code, 204)
        self.assertFalse(models.Tag.objects.filter(id=tag.id).exists())


class VolumeStorageApiTest(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user(USER)
        self.storage = models.VolumeStorage.objects.create(name="Storage Volume One")

    def test_listing_requires_authentication(self):
        self.assertEqual(self.get("/volumestorage").status_code, 401)
        response = self.get("/volumestorage", user=self.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [s["name"] for s in response.json()["volumestorages"]],
            ["Storage Volume One"],
        )

    def test_reading_one_is_administrator_only(self):
        path = f"/volumestorage/{self.storage.id}"
        self.assertEqual(self.get(path, user=self.user).status_code, 401)

        self.administrators = (ADMIN_KC_ID,)
        admin = make_user(ADMIN_KC_ID)
        self.assertEqual(self.get(path, user=admin).status_code, 200)

    def test_create(self):
        response = self.post("/volumestorage", json={"name": "Another"}, user=self.user)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(models.VolumeStorage.objects.count(), 2)
