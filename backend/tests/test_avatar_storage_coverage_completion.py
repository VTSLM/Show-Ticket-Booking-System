import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from PIL import Image

# Import the service module from the project test environment.
import services.avatar_storage as av


class FakeResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


def make_image(fmt="PNG", size=(32, 20), mode="RGB") -> bytes:
    img = Image.new(mode, size)
    if mode in ("RGBA", "LA"):
        # Make a non-opaque pixel so the alpha compositing path is exercised.
        px = img.load()
        if mode == "RGBA":
            px[0, 0] = (255, 0, 0, 128)
        else:
            px[0, 0] = (128, 128)
    elif mode == "P":
        img.putpalette(bytes([255, 0, 0] * 256))
        img.putpixel((0, 0), 1)
    out = io.BytesIO()
    img.save(out, format=fmt)
    return out.getvalue()


def test_headers_with_and_without_content_type():
    with patch.object(av, "SUPABASE_SERVICE_KEY", "secret"):
        assert av._headers() == {
            "Authorization": "Bearer secret",
            "apiKey": "secret",
        }
        assert av._headers("image/jpeg") == {
            "Authorization": "Bearer secret",
            "apiKey": "secret",
            "Content-Type": "image/jpeg",
        }


def test_base_requires_storage_configuration():
    with patch.object(av, "SUPABASE_URL", ""), patch.object(av, "SUPABASE_SERVICE_KEY", "secret"):
        with pytest.raises(av.AvatarError, match="Photo storage is not configured"):
            av._base()

    with patch.object(av, "SUPABASE_URL", "https://supabase.example/"), patch.object(av, "SUPABASE_SERVICE_KEY", ""):
        with pytest.raises(av.AvatarError, match="Photo storage is not configured"):
            av._base()


def test_base_strips_trailing_slash():
    with (
        patch.object(av, "SUPABASE_URL", "https://supabase.example///"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        assert av._base() == "https://supabase.example/storage/v1"


def test_process_image_rejects_oversized_upload():
    data = b"x" * (av.MAX_UPLOAD_BYTES + 1)
    with pytest.raises(av.AvatarError, match="2 MB or smaller"):
        av.process_image(data)


@pytest.mark.parametrize("bad_data", [b"not-an-image", b"\x89PNG\r\n\x1a\ntruncated"])
def test_process_image_rejects_invalid_image_data(bad_data):
    with pytest.raises(av.AvatarError, match="Upload a JPG, PNG or WebP image"):
        av.process_image(bad_data)


def test_process_image_rejects_valid_but_unsupported_format():
    # BMP is a real image but is not in ALLOWED_FORMATS.
    data = make_image("BMP")
    with pytest.raises(av.AvatarError, match="Upload a JPG, PNG or WebP image"):
        av.process_image(data)


def test_process_image_rgb_png_is_normalized_and_resized():
    data = make_image("PNG", size=(900, 700), mode="RGB")
    result = av.process_image(data)
    with Image.open(io.BytesIO(result)) as img:
        assert img.format == "JPEG"
        assert img.mode == "RGB"
        assert img.size == (512, 398)


def test_process_image_rgba_composites_alpha_and_resizes():
    data = make_image("PNG", size=(700, 500), mode="RGBA")
    result = av.process_image(data)
    with Image.open(io.BytesIO(result)) as img:
        assert img.format == "JPEG"
        assert img.mode == "RGB"
        assert img.size == (512, 366)


def test_process_image_la_composites_alpha():
    data = make_image("PNG", size=(40, 30), mode="LA")
    result = av.process_image(data)
    with Image.open(io.BytesIO(result)) as img:
        assert img.format == "JPEG"
        assert img.mode == "RGB"
        assert img.size == (40, 30)


def test_process_image_palette_mode_is_composited():
    data = make_image("PNG", size=(20, 15), mode="P")
    result = av.process_image(data)
    with Image.open(io.BytesIO(result)) as img:
        assert img.format == "JPEG"
        assert img.mode == "RGB"
        assert img.size == (20, 15)


def test_process_image_webp_is_accepted():
    data = make_image("WEBP", size=(64, 48), mode="RGB")
    result = av.process_image(data)
    with Image.open(io.BytesIO(result)) as img:
        assert img.format == "JPEG"
        assert img.mode == "RGB"
        assert img.size == (64, 48)


def test_public_url_and_path_from_url():
    with (
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        url = av.public_url("user-1/photo.jpg")
        assert url == "https://supabase.example/storage/v1/object/public/avatars/user-1/photo.jpg"
        assert av.path_from_url(url) == "user-1/photo.jpg"
        assert av.path_from_url(None) is None
        assert av.path_from_url("") is None
        assert av.path_from_url("https://other.example/photo.jpg") is None


def test_ensure_public_bucket_returns_when_bucket_exists():
    client = MagicMock()
    client.get = AsyncMock(return_value=FakeResponse(200))

    with (
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        import asyncio

        asyncio.run(av._ensure_public_bucket(client))

    client.get.assert_awaited_once()
    client.post.assert_not_called()


@pytest.mark.asyncio
async def test_ensure_public_bucket_creates_bucket_on_missing_bucket():
    client = MagicMock()
    client.get = AsyncMock(return_value=FakeResponse(404))
    client.post = AsyncMock(return_value=FakeResponse(201))

    with (
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        await av._ensure_public_bucket(client)

    client.get.assert_awaited_once()
    client.post.assert_awaited_once()
    kwargs = client.post.await_args.kwargs
    assert kwargs["json"]["id"] == "avatars"
    assert kwargs["json"]["public"] is True
    assert kwargs["json"]["file_size_limit"] == av.MAX_UPLOAD_BYTES
    assert kwargs["json"]["allowed_mime_types"] == ["image/jpeg"]


@pytest.mark.asyncio
async def test_ensure_public_bucket_accepts_already_exists_response():
    client = MagicMock()
    client.get = AsyncMock(return_value=FakeResponse(404))
    client.post = AsyncMock(return_value=FakeResponse(400, "Bucket already exists"))

    with (
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        await av._ensure_public_bucket(client)


@pytest.mark.asyncio
async def test_ensure_public_bucket_raises_on_unrecoverable_create_error():
    client = MagicMock()
    client.get = AsyncMock(return_value=FakeResponse(404))
    client.post = AsyncMock(return_value=FakeResponse(500, "server error"))

    with (
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        with pytest.raises(av.AvatarError, match="Could not prepare photo storage"):
            await av._ensure_public_bucket(client)


class FakeAsyncClient:
    def __init__(self, get_response, post_responses=None, request_response=None):
        self.get_response = get_response
        self.post_responses = list(post_responses or [])
        self.request_response = request_response
        self.posts = []
        self.requests = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, *args, **kwargs):
        return self.get_response

    async def post(self, *args, **kwargs):
        self.posts.append((args, kwargs))
        return self.post_responses.pop(0)

    async def request(self, *args, **kwargs):
        self.requests.append((args, kwargs))
        return self.request_response


@pytest.mark.asyncio
async def test_upload_avatar_success_creates_unique_jpg_path_and_returns_public_url():
    client = FakeAsyncClient(
        FakeResponse(200),
        [FakeResponse(201)],
    )
    with (
        patch.object(av.httpx, "AsyncClient", return_value=client),
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
        patch.object(av.uuid, "uuid4", return_value=SimpleNamespace(hex="abc123")),
    ):
        result = await av.upload_avatar("user-1", b"jpeg-data")

    assert result == "https://supabase.example/storage/v1/object/public/avatars/user-1/abc123.jpg"
    assert len(client.posts) == 1
    args, kwargs = client.posts[0]
    assert args[0] == "https://supabase.example/storage/v1/object/avatars/user-1/abc123.jpg"
    assert kwargs["content"] == b"jpeg-data"
    assert kwargs["headers"]["Content-Type"] == "image/jpeg"


@pytest.mark.asyncio
async def test_upload_avatar_raises_when_storage_upload_fails():
    client = FakeAsyncClient(
        FakeResponse(200),
        [FakeResponse(400, "bad upload")],
    )
    with (
        patch.object(av.httpx, "AsyncClient", return_value=client),
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
        patch.object(av.uuid, "uuid4", return_value=SimpleNamespace(hex="abc123")),
    ):
        with pytest.raises(av.AvatarError, match="Could not save the photo"):
            await av.upload_avatar("user-1", b"jpeg-data")


@pytest.mark.asyncio
async def test_delete_avatar_ignores_missing_or_external_urls():
    with (
        patch.object(av.httpx, "AsyncClient") as client_cls,
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        await av.delete_avatar(None)
        await av.delete_avatar("")
        await av.delete_avatar("https://other.example/avatar.jpg")
    client_cls.assert_not_called()


@pytest.mark.asyncio
async def test_delete_avatar_sends_delete_request_for_managed_url():
    client = FakeAsyncClient(FakeResponse(200), request_response=FakeResponse(200))
    with (
        patch.object(av.httpx, "AsyncClient", return_value=client),
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        await av.delete_avatar("https://supabase.example/storage/v1/object/public/avatars/u1/old.jpg")

    assert len(client.requests) == 1
    args, kwargs = client.requests[0]
    assert args[0] == "DELETE"
    assert args[1] == "https://supabase.example/storage/v1/object/avatars"
    assert kwargs["json"] == {"prefixes": ["u1/old.jpg"]}
    assert kwargs["headers"]["Content-Type"] == "application/json"


@pytest.mark.asyncio
async def test_delete_avatar_swallows_http_error():
    class ErrorClient(FakeAsyncClient):
        async def request(self, *args, **kwargs):
            raise httpx.HTTPError("network failure")

    client = ErrorClient(FakeResponse(200))
    with (
        patch.object(av.httpx, "AsyncClient", return_value=client),
        patch.object(av, "SUPABASE_URL", "https://supabase.example"),
        patch.object(av, "SUPABASE_SERVICE_KEY", "secret"),
    ):
        await av.delete_avatar("https://supabase.example/storage/v1/object/public/avatars/u1/old.jpg")


def test_avatar_error_is_exception():
    err = av.AvatarError("safe message")
    assert isinstance(err, Exception)
    assert str(err) == "safe message"
