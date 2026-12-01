"""Prepare post attachments before Django writes them to storage."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import TemporaryUploadedFile

from apps.common.utils import (
    IMAGE_EXTENSIONS,
    compress_image_to_webp,
    validate_post_file,
)

VIDEO_FORMATS = {'.mp4': 'mov', '.mov': 'mov', '.webm': 'matroska'}


def prepare_post_media(upload, creator):
    validate_post_file(upload)
    suffix = Path(upload.name).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return compress_image_to_webp(upload, watermark=f'famscribe.com/creator/{creator.slug}')
    return upload


def video_poster(source, input_options):
    try:
        frame = subprocess.run(
            [
                'ffmpeg',
                '-v',
                'error',
                '-nostdin',
                '-threads',
                '1',
                '-filter_threads',
                '1',
                *input_options,
                '-max_pixels',
                '20000000',
                '-i',
                str(source),
                '-map',
                '0:V:0',
                '-frames:v',
                '1',
                '-vf',
                "scale='min(480,iw)':'min(270,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                '-c:v',
                'libwebp',
                '-quality',
                '74',
                '-f',
                'webp',
                'pipe:1',
            ],
            check=True,
            timeout=5,
            stdin=subprocess.DEVNULL,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return ContentFile(frame, name='poster.webp') if frame else None


def process_video(upload, original_name):
    input_format = VIDEO_FORMATS[Path(original_name).suffix.lower()]
    result = TemporaryUploadedFile(Path(upload.name).stem + '.mp4', 'video/mp4', 0, None)
    try:
        with TemporaryDirectory(prefix='famscribe-post-video-') as directory:
            source = Path(directory) / 'source'
            with source.open('wb') as target:
                for chunk in upload.chunks():
                    target.write(chunk)

            input_options = ['-protocol_whitelist', 'file', '-f', input_format]
            probe = subprocess.run(
                [
                    'ffprobe',
                    '-v',
                    'error',
                    *input_options,
                    '-max_pixels',
                    '20000000',
                    '-show_entries',
                    'stream=codec_type,width,height:stream_disposition=attached_pic',
                    '-of',
                    'json',
                    str(source),
                ],
                check=True,
                timeout=5,
                stdin=subprocess.DEVNULL,
                capture_output=True,
            )
            streams = json.loads(probe.stdout).get('streams', [])
            videos = [
                stream
                for stream in streams
                if stream.get('codec_type') == 'video'
                and not stream.get('disposition', {}).get('attached_pic')
            ]
            if not videos:
                raise ValidationError('Upload a file with a video track.')
            if any(
                not 0 < stream.get('width', 0) * stream.get('height', 0) <= 20_000_000
                for stream in videos
            ):
                raise ValidationError('Video frames must contain at most 20 million pixels.')
            poster = video_poster(source, input_options)
            if len(videos) > 1 or any(
                stream.get('codec_type') in ('subtitle', 'attachment')
                or stream.get('disposition', {}).get('attached_pic')
                for stream in streams
            ):
                return upload, poster  # Preserve captions, artwork, and alternate video tracks.

            subprocess.run(
                [
                    'ffmpeg',
                    '-v',
                    'error',
                    '-xerror',
                    '-nostdin',
                    '-y',
                    '-filter_threads',
                    '2',
                    *input_options,
                    '-threads',
                    '2',
                    '-max_pixels',
                    '20000000',
                    '-i',
                    str(source),
                    '-map',
                    '0:V:0',
                    '-map',
                    '0:a?',
                    '-vf',
                    "scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
                    '-fpsmax',
                    '30',
                    '-c:v',
                    'libx264',
                    '-preset',
                    'veryfast',
                    '-crf',
                    '23',
                    '-pix_fmt',
                    'yuv420p',
                    '-threads',
                    '2',
                    '-c:a',
                    'aac',
                    '-b:a',
                    '128k',
                    '-movflags',
                    '+faststart',
                    '-map_metadata',
                    '-1',
                    # Leave room for the muxer to stop. A capped output is always discarded.
                    '-fs',
                    str(upload.size * 2),
                    '-f',
                    'mp4',
                    result.temporary_file_path(),
                ],
                check=True,
                timeout=45,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        result.size = Path(result.temporary_file_path()).stat().st_size
        if not result.size:
            raise ValidationError('The video could not be processed.')
        if result.size >= upload.size:
            return upload, poster
        result.seek(0)
        compressed, result = result, None
        return compressed, poster
    except subprocess.TimeoutExpired as error:
        raise ValidationError(
            'Video processing took too long. Try a shorter or smaller clip.'
        ) from error
    except (subprocess.CalledProcessError, ValueError) as error:
        raise ValidationError(
            'The video could not be processed. Try exporting it as MP4.'
        ) from error
    finally:
        if result is not None:
            result.close()
        upload.seek(0)
