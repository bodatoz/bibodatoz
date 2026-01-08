# apps/admin_produksi/utils_profile.py

from PIL import Image
from io import BytesIO
from django.core.files.uploadedfile import InMemoryUploadedFile
import sys


def optimize_image(image_file, max_width=400, quality=85):
    """
    Optimize avatar image
    """
    try:
        img = Image.open(image_file)

        # Convert RGBA to RGB if necessary
        if img.mode in ('RGBA', 'LA', 'P'):
            background = Image.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            background.paste(img, mask=img.split()
                             [-1] if img.mode == 'RGBA' else None)
            img = background

        # Resize if width > max_width
        if img.width > max_width:
            ratio = max_width / img.width
            new_height = int(img.height * ratio)
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

        # Save to BytesIO
        output = BytesIO()
        img.save(output, format='JPEG', quality=quality, optimize=True)
        output.seek(0)

        # Create new InMemoryUploadedFile
        return InMemoryUploadedFile(
            output, 'ImageField',
            f"{image_file.name.split('.')[0]}.jpg",
            'image/jpeg',
            sys.getsizeof(output), None
        )
    except Exception as e:
        print(f"Error optimizing avatar: {e}")
        return image_file


def optimize_cover_image(image_file, max_width=1200, quality=85):
    """
    Optimize cover image
    """
    try:
        img = Image.open(image_file)

        # Convert RGBA to RGB if necessary
        if img.mode in ('RGBA', 'LA', 'P'):
            background = Image.new('RGB', img.size, (255, 255, 255))
            if img.mode == 'P':
                img = img.convert('RGBA')
            background.paste(img, mask=img.split()
                             [-1] if img.mode == 'RGBA' else None)
            img = background

        # Resize if width > max_width
        if img.width > max_width:
            ratio = max_width / img.width
            new_height = int(img.height * ratio)
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

        # Save to BytesIO
        output = BytesIO()
        img.save(output, format='JPEG', quality=quality, optimize=True)
        output.seek(0)

        # Create new InMemoryUploadedFile
        return InMemoryUploadedFile(
            output, 'ImageField',
            f"{image_file.name.split('.')[0]}.jpg",
            'image/jpeg',
            sys.getsizeof(output), None
        )
    except Exception as e:
        print(f"Error optimizing cover: {e}")
        return image_file


def optimize_signature(image_file, max_width=600, quality=90):
    """
    Optimize signature image - maintain transparency for PNG
    Signature should be clear and high quality for official documents
    """
    try:
        img = Image.open(image_file)

        # Keep RGBA mode for transparency (recommended for signatures)
        if img.mode not in ('RGBA', 'LA'):
            # Convert to RGBA if not already
            if img.mode == 'P':
                img = img.convert('RGBA')
            elif img.mode == 'RGB':
                # Add alpha channel
                img = img.convert('RGBA')

        # Resize if width > max_width (maintain aspect ratio)
        if img.width > max_width:
            ratio = max_width / img.width
            new_height = int(img.height * ratio)
            img = img.resize((max_width, new_height), Image.Resampling.LANCZOS)

        # Save to BytesIO
        output = BytesIO()

        # Save as PNG to maintain transparency
        img.save(output, format='PNG', quality=quality, optimize=True)
        output.seek(0)

        # Create new InMemoryUploadedFile
        return InMemoryUploadedFile(
            output, 'ImageField',
            f"{image_file.name.split('.')[0]}.png",
            'image/png',
            sys.getsizeof(output), None
        )
    except Exception as e:
        print(f"Error optimizing signature: {e}")
        return image_file
