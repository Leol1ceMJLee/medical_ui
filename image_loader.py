"""
image_loader.py - 医学影像加载工具
支持常见的医学影像格式：DICOM、NIFTI、以及标准图像格式
"""
import os
from pathlib import Path
from typing import Optional
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtCore import Qt
import numpy as np


def load_medical_image(file_path: str, max_width: int = 512, max_height: int = 512) -> Optional[QPixmap]:
    """
    加载医学影像文件并转换为QPixmap
    
    支持的格式：
    - 标准图像：JPG, JPEG, PNG, BMP, TIFF, GIF, WEBP
    - 医学影像：DICOM (.dcm, .dicom), NIFTI (.nii, .nii.gz)
    
    Args:
        file_path: 影像文件路径
        max_width: 最大宽度（用于预览）
        max_height: 最大高度（用于预览）
    
    Returns:
        QPixmap对象或None（加载失败时）
    """
    if not os.path.exists(file_path):
        return None
    
    file_ext = Path(file_path).suffix.lower()
    
    # 尝试直接用QPixmap加载（适用于标准图像格式）
    pixmap = QPixmap(file_path)
    if not pixmap.isNull():
        return pixmap
    
    # 如果QPixmap加载失败，尝试使用专门的库
    try:
        # DICOM格式
        if file_ext in ['.dcm', '.dicom']:
            return _load_dicom(file_path, max_width, max_height)
        
        # NIFTI格式
        elif file_ext in ['.nii', '.gz']:
            return _load_nifti(file_path, max_width, max_height)
        
        # 其他格式尝试使用PIL
        else:
            return _load_with_pil(file_path, max_width, max_height)
    
    except Exception as e:
        print(f"加载影像失败: {file_path}, 错误: {e}")
        return None


def _load_dicom(file_path: str, max_width: int, max_height: int) -> Optional[QPixmap]:
    """使用pydicom加载DICOM文件"""
    try:
        import pydicom
        from pydicom.pixel_data_handlers.util import apply_modality_lut, apply_voi_lut
    except ImportError:
        print("需要安装pydicom: pip install pydicom")
        return None
    
    try:
        # 读取DICOM文件
        ds = pydicom.dcmread(file_path)
        
        # 获取像素数据
        if not hasattr(ds, 'pixel_array'):
            return None
        
        img_array = ds.pixel_array
        
        # 应用DICOM的调制和窗口转换
        try:
            img_array = apply_modality_lut(img_array, ds)
            img_array = apply_voi_lut(img_array, ds)
        except Exception:
            pass
        
        # 归一化到0-255范围
        img_array = _normalize_array(img_array)
        
        # 转换为QPixmap
        return _array_to_pixmap(img_array, max_width, max_height)
    
    except Exception as e:
        print(f"DICOM加载失败: {e}")
        return None


def _load_nifti(file_path: str, max_width: int, max_height: int) -> Optional[QPixmap]:
    """使用nibabel加载NIFTI文件（显示中间切片）"""
    try:
        import nibabel as nib
    except ImportError:
        print("需要安装nibabel: pip install nibabel")
        return None
    
    try:
        # 读取NIFTI文件
        img = nib.load(file_path)
        img_array = img.get_fdata()
        
        # 获取中间切片（通常是轴向切片）
        if len(img_array.shape) >= 3:
            mid_slice = img_array.shape[2] // 2
            img_array = img_array[:, :, mid_slice]
        elif len(img_array.shape) == 2:
            pass  # 已经是2D
        else:
            return None
        
        # 归一化到0-255范围
        img_array = _normalize_array(img_array)
        
        # 转换为QPixmap
        return _array_to_pixmap(img_array, max_width, max_height)
    
    except Exception as e:
        print(f"NIFTI加载失败: {e}")
        return None


def _load_with_pil(file_path: str, max_width: int, max_height: int) -> Optional[QPixmap]:
    """使用PIL/Pillow加载图像（更广泛的格式支持）"""
    try:
        from PIL import Image
    except ImportError:
        print("需要安装Pillow: pip install Pillow")
        return None
    
    try:
        # 使用PIL打开图像
        pil_image = Image.open(file_path)
        
        # 转换为RGB模式（如果需要）
        if pil_image.mode not in ['RGB', 'L']:
            pil_image = pil_image.convert('RGB')
        
        # 转换为numpy数组
        img_array = np.array(pil_image)
        
        # 转换为QPixmap
        return _array_to_pixmap(img_array, max_width, max_height)
    
    except Exception as e:
        print(f"PIL加载失败: {e}")
        return None


def _normalize_array(img_array: np.ndarray) -> np.ndarray:
    """将图像数组归一化到0-255范围"""
    img_array = img_array.astype(float)
    
    # 处理NaN和Inf
    img_array = np.nan_to_num(img_array, nan=0.0, posinf=255.0, neginf=0.0)
    
    # 归一化到0-255
    img_min = img_array.min()
    img_max = img_array.max()
    
    if img_max > img_min:
        img_array = (img_array - img_min) / (img_max - img_min) * 255.0
    else:
        img_array = np.zeros_like(img_array)
    
    return img_array.astype(np.uint8)


def _array_to_pixmap(img_array: np.ndarray, max_width: int, max_height: int) -> Optional[QPixmap]:
    """将numpy数组转换为QPixmap"""
    try:
        # 确保是uint8类型
        if img_array.dtype != np.uint8:
            img_array = _normalize_array(img_array)
        
        # 处理不同的数组形状
        if len(img_array.shape) == 2:
            # 灰度图像
            height, width = img_array.shape
            bytes_per_line = width
            qimage = QImage(img_array.data, width, height, bytes_per_line, QImage.Format_Grayscale8)
        
        elif len(img_array.shape) == 3:
            height, width, channels = img_array.shape
            bytes_per_line = width * channels
            
            if channels == 3:
                # RGB图像
                qimage = QImage(img_array.data, width, height, bytes_per_line, QImage.Format_RGB888)
            elif channels == 4:
                # RGBA图像
                qimage = QImage(img_array.data, width, height, bytes_per_line, QImage.Format_RGBA8888)
            else:
                return None
        else:
            return None
        
        # 转换为QPixmap
        pixmap = QPixmap.fromImage(qimage.copy())
        
        # 缩放到合适大小
        if pixmap.width() > max_width or pixmap.height() > max_height:
            pixmap = pixmap.scaled(max_width, max_height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        
        return pixmap
    
    except Exception as e:
        print(f"数组转换失败: {e}")
        return None


def get_supported_formats() -> str:
    """返回支持的文件格式列表（用于文件对话框）"""
    formats = [
        "*.jpg", "*.jpeg", "*.png", "*.bmp", "*.gif", "*.tiff", "*.tif", "*.webp",  # 标准格式
        "*.dcm", "*.dicom",  # DICOM
        "*.nii", "*.nii.gz",  # NIFTI
    ]
    return " ".join(formats)


def get_format_description() -> str:
    """返回格式描述（用于文件对话框）"""
    return f"所有支持的影像 ({get_supported_formats()});;DICOM文件 (*.dcm *.dicom);;NIFTI文件 (*.nii *.nii.gz);;标准图像 (*.jpg *.jpeg *.png *.bmp *.tiff *.gif *.webp);;所有文件 (*.*)"
