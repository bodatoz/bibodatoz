# apps/maintenance/utils_profile.py - NEW FILE

from PIL import Image
from io import BytesIO
from django.core.files.uploadedfile import InMemoryUploadedFile
import sys


def optimize_image(image_field, max_width=800, quality=85):
    """
    Optimize uploaded image by resizing and compressing
    
    Args:
        image_field: Django ImageField
        max_width: Maximum width in pixels (default 800)
        quality: JPEG quality 1-100 (default 85)
    
    Returns:
        Optimized InMemoryUploadedFile
    """
    if not image_field:
        return None
    
    try:
        # Open image
        img = Image.open(image_field)
        
        # Convert RGBA to RGB if necessary
        if img.mode in ('RGBA', 'LA', 'P'):
            background = Image.new('RGB', img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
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
        
        # Create InMemoryUploadedFile
        return InMemoryUploadedFile(
            output,
            'ImageField',
            f"{image_field.name.split('.')[0]}.jpg",
            'image/jpeg',
            sys.getsizeof(output),
            None
        )
    except Exception as e:
        # If optimization fails, return original
        print(f"Image optimization error: {e}")
        return image_field


def optimize_cover_image(image_field, max_width=1200, quality=85):
    """
    Optimize cover image (wider format)
    """
    return optimize_image(image_field, max_width=max_width, quality=quality)