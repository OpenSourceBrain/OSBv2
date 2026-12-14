from workspaces import models
from workspaces.exceptions import BadRequest, NotAuthorized, NotFoundError
from workspaces.helpers.filtering import generic_search_qs, paginate_envelope
from workspaces.schema import VolumeStorage
from workspaces.services.auth import is_administrator, keycloak_user_id


def to_dto(storage: models.VolumeStorage) -> VolumeStorage:
    return VolumeStorage(id=storage.id, name=storage.name)


def search(request, page=1, per_page=20, q=None):
    from workspaces.utils.qparser import parse_q

    filters = parse_q(q, models.VolumeStorage) if q else None
    qs = generic_search_qs(models.VolumeStorage, filters)
    return paginate_envelope(qs, page, per_page, "volumestorages", to_dto)


def get(request, storage_id) -> VolumeStorage:
    storage = models.VolumeStorage.objects.filter(id=storage_id).first()
    if storage is None:
        raise NotFoundError(f"volumestorage with id {storage_id} not found.")
    # Reading a single volume storage stays administrator-only, as it was.
    if not is_administrator(keycloak_user_id(request)):
        raise NotAuthorized("Access to the requested resources not authorized")
    return to_dto(storage)


def create(request, payload: VolumeStorage) -> VolumeStorage:
    if payload.id is not None and models.VolumeStorage.objects.filter(
        id=payload.id
    ).exists():
        raise BadRequest(f"VolumeStorage with id {payload.id} already exists.")
    storage = models.VolumeStorage.objects.create(name=payload.name)
    return to_dto(storage)


def update(request, storage_id, payload: VolumeStorage) -> VolumeStorage:
    storage = models.VolumeStorage.objects.filter(id=storage_id).first()
    if storage is None:
        raise NotFoundError(f"volumestorage with id {storage_id} not found.")
    storage.name = payload.name
    storage.save()
    return to_dto(storage)


def delete(request, storage_id):
    storage = models.VolumeStorage.objects.filter(id=storage_id).first()
    if storage is None:
        raise NotFoundError(f"volumestorage with id {storage_id} not found.")
    storage.delete()
