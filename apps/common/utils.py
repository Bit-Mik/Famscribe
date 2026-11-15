from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
VIDEO_TYPES = {'.mp4': 'video/mp4', '.webm': 'video/webm', '.mov': 'video/quicktime'}
PRODUCT_EXTENSIONS = (
    IMAGE_EXTENSIONS | set(VIDEO_TYPES) | {'.pdf', '.zip', '.epub', '.txt', '.csv', '.mp3', '.wav'}
)


def money_to_paise(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
            raise ValueError
        return int(amount * 100)
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError('Enter a nonnegative amount with at most two decimal places.')


def validate_price(value):
    if value != 0 and value < 4900:
        raise ValidationError('Paid items must cost at least ₹49. Use 0 for free items.')


def validate_upload(upload, extensions=PRODUCT_EXTENSIONS, max_bytes=100 * 1024 * 1024):
    if not upload or getattr(upload, '_committed', False):
        return
    suffix = Path(upload.name).suffix.lower()
    if suffix not in extensions:
        raise ValidationError('This file type is not supported.')
    if upload.size <= 0 or upload.size > max_bytes:
        raise ValidationError(
            f'File size must be between 1 byte and {max_bytes // (1024 * 1024)} MB.'
        )
    try:
        upload.seek(0)
        header = upload.read(16)
        if suffix == '.pdf' and not header.startswith(b'%PDF-'):
            raise ValidationError('Upload a valid PDF document.')
        if suffix in {'.zip', '.epub'} and not header.startswith(b'PK'):
            raise ValidationError('Upload a valid archive.')
        if suffix == '.mp4' and header[4:8] != b'ftyp':
            raise ValidationError('Upload a valid MP4 video.')
        if suffix == '.webm' and not header.startswith(b'\x1a\x45\xdf\xa3'):
            raise ValidationError('Upload a valid WebM video.')
        if suffix == '.mov' and header[4:8] not in {b'ftyp', b'moov', b'mdat', b'wide', b'free'}:
            raise ValidationError('Upload a valid QuickTime video.')
        if suffix in IMAGE_EXTENSIONS:
            from PIL import Image, UnidentifiedImageError

            try:
                upload.seek(0)
                with Image.open(upload) as image:
                    if image.width * image.height > 20_000_000:
                        raise ValidationError('Images must contain at most 20 million pixels.')
                    image.verify()
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
                raise ValidationError('Upload a valid image.')
    finally:
        upload.seek(0)


def validate_product_file(upload):
    validate_upload(upload)


def validate_post_file(upload):
    validate_upload(upload, IMAGE_EXTENSIONS | set(VIDEO_TYPES) | {'.pdf'}, 50 * 1024 * 1024)


def validate_kyc_file(upload):
    validate_upload(upload, {'.jpg', '.jpeg', '.png', '.webp', '.pdf'}, 10 * 1024 * 1024)


def validate_image_file(upload):
    validate_upload(upload, IMAGE_EXTENSIONS, 10 * 1024 * 1024)


def compress_image_to_webp(uploaded_image, watermark=None):
    validate_image_file(uploaded_image)
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    try:
        uploaded_image.seek(0)
        with Image.open(uploaded_image) as original:
            img = ImageOps.exif_transpose(original).convert('RGBA')
            img.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            background = Image.new('RGBA', img.size, 'white')
            img = Image.alpha_composite(background, img).convert('RGB')
            if watermark:
                draw = ImageDraw.Draw(img)
                font = ImageFont.load_default(size=max(12, img.width // 35))
                box = draw.textbbox((0, 0), watermark, font=font)
                position = (max(4, img.width - box[2] - 15), max(4, img.height - box[3] - 15))
                draw.text(
                    position,
                    watermark,
                    font=font,
                    fill='white',
                    stroke_width=1,
                    stroke_fill='black',
                )
            output = BytesIO()
            img.save(output, format='WEBP', quality=80)
        return ContentFile(output.getvalue(), name=Path(uploaded_image.name).stem + '.webp')
    except (OSError, ValueError) as error:
        raise ValidationError('The image could not be processed.') from error
    finally:
        uploaded_image.seek(0)
