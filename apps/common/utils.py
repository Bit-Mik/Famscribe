from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from xml.parsers import expat

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.gif'}
VIDEO_TYPES = {'.mp4': 'video/mp4', '.webm': 'video/webm', '.mov': 'video/quicktime'}
PRODUCT_EXTENSIONS = (
    IMAGE_EXTENSIONS
    | set(VIDEO_TYPES)
    | {
        '.svg',
        '.bmp',
        '.tif',
        '.tiff',
        '.avif',
        '.pdf',
        '.zip',
        '.7z',
        '.rar',
        '.epub',
        '.txt',
        '.csv',
        '.docx',
        '.xlsx',
        '.pptx',
        '.mp3',
        '.wav',
        '.ogg',
        '.flac',
        '.aac',
        '.m4a',
        '.aif',
        '.aiff',
        '.m4v',
        '.avi',
        '.mkv',
    }
)
PRODUCT_MAX_BYTES = 100 * 1024 * 1024
IMAGE_MAX_BYTES = 10 * 1024 * 1024
PRODUCT_IMAGE_EXTENSIONS = IMAGE_EXTENSIONS | {'.bmp', '.tif', '.tiff', '.avif'}
FILE_SIGNATURES = {
    '.pdf': [(0, (b'%PDF-',))],
    '.zip': [(0, (b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08'))],
    '.7z': [(0, (b'7z\xbc\xaf\x27\x1c',))],
    '.rar': [(0, (b'Rar!\x1a\x07',))],
    '.mp4': [(4, (b'ftyp',))],
    '.mov': [(4, (b'ftyp', b'moov', b'mdat', b'wide', b'free'))],
    '.webm': [(0, (b'\x1a\x45\xdf\xa3',))],
    '.avi': [(0, (b'RIFF',)), (8, (b'AVI ',))],
    '.wav': [(0, (b'RIFF',)), (8, (b'WAVE',))],
    '.ogg': [(0, (b'OggS',))],
    '.flac': [(0, (b'fLaC',))],
    '.aiff': [(0, (b'FORM',)), (8, (b'AIFF', b'AIFC'))],
}
for _extension, _source in {
    '.epub': '.zip',
    '.docx': '.zip',
    '.xlsx': '.zip',
    '.pptx': '.zip',
    '.m4v': '.mp4',
    '.m4a': '.mp4',
    '.mkv': '.webm',
    '.aif': '.aiff',
}.items():
    FILE_SIGNATURES[_extension] = FILE_SIGNATURES[_source]


def product_upload_policy():
    """The browser uses the same format, signature and size rules as uploads."""
    return {
        'extensions': sorted(PRODUCT_EXTENSIONS),
        'image_extensions': sorted(IMAGE_EXTENSIONS),
        'product_image_extensions': sorted(PRODUCT_IMAGE_EXTENSIONS),
        'max_bytes': PRODUCT_MAX_BYTES,
        'image_max_bytes': IMAGE_MAX_BYTES,
        'image_max_pixels': 20_000_000,
        'min_paid_price_paise': settings.MIN_PAID_PRICE_PAISE,
        'signatures': {
            extension: [
                {'offset': offset, 'headers': [header.hex() for header in headers]}
                for offset, headers in rules
            ]
            for extension, rules in FILE_SIGNATURES.items()
        },
    }


def validate_svg(upload):
    parser = expat.ParserCreate(namespace_separator='}')
    root_seen = False

    def element(name, attributes):
        nonlocal root_seen
        if not root_seen:
            if name not in {'svg', 'http://www.w3.org/2000/svg}svg'}:
                raise ValidationError('Upload a valid SVG image.')
            root_seen = True

    def reject_declaration(*args):
        raise ValidationError('SVG images must not contain document types or entity declarations.')

    parser.StartElementHandler = element
    parser.StartDoctypeDeclHandler = reject_declaration
    parser.EntityDeclHandler = reject_declaration
    parser.ExternalEntityRefHandler = reject_declaration
    try:
        upload.seek(0)
        for chunk in iter(lambda: upload.read(64 * 1024), b''):
            parser.Parse(chunk, False)
        parser.Parse(b'', True)
        if not root_seen:
            raise ValidationError('Upload a valid SVG image.')
    except expat.ExpatError as error:
        raise ValidationError('Upload a valid SVG image.') from error


def money_to_paise(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
            raise ValueError
        return int(amount * 100)
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError('Enter a nonnegative amount with at most two decimal places.')


def validate_price(value):
    minimum = settings.MIN_PAID_PRICE_PAISE
    if value != 0 and value < minimum:
        raise ValidationError(
            f'Paid items must cost at least ₹{minimum // 100}. Use 0 for free items.'
        )


def validate_upload(upload, extensions=PRODUCT_EXTENSIONS, max_bytes=PRODUCT_MAX_BYTES):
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
        for offset, signatures in FILE_SIGNATURES.get(suffix, []):
            if not any(header[offset:].startswith(signature) for signature in signatures):
                raise ValidationError(f'Upload a valid {suffix[1:].upper()} file.')
        if suffix == '.mp3' and not (
            header.startswith(b'ID3')
            or len(header) >= 2
            and header[0] == 255
            and header[1] & 224 == 224
        ):
            raise ValidationError('Upload a valid MP3 audio file.')
        if suffix == '.aac' and not (
            len(header) >= 2 and header[0] == 255 and header[1] & 246 == 240
        ):
            raise ValidationError('Upload a valid AAC audio file.')
        if suffix == '.svg':
            validate_svg(upload)
        if suffix in PRODUCT_IMAGE_EXTENSIONS:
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
    validate_upload(upload, IMAGE_EXTENSIONS, IMAGE_MAX_BYTES)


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
