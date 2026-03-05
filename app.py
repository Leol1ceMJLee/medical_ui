import sys
import json
from datetime import date, datetime
from typing import Optional

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QTabWidget, QFormLayout,
    QLineEdit, QDateEdit, QComboBox, QTextEdit, QSpinBox, QDoubleSpinBox,
    QToolBar, QLabel, QMessageBox, QSplitter,
    QStatusBar, QDialog, QDialogButtonBox, QPushButton, QFileDialog,
    QScrollArea, QGroupBox, QGridLayout, QButtonGroup, QRadioButton,
    QColorDialog, QInputDialog, QRubberBand,
)
from PySide6.QtCore import Qt, QDate, QSize, QRect, QPoint
from PySide6.QtGui import QAction, QFont, QPixmap, QPainter, QPen, QColor, QImage, QPainterPath

from db import init_db, engine
from models import Patient, MedicalImage
from logger import save_log, tail_logs
from image_loader import load_medical_image, get_format_description
from backup import export_patient_data, save_backup_to_file, load_backup_from_file, import_patient_data, CloudSyncAPI
from sqlmodel import Session, select, desc
import os
import shutil
from pathlib import Path

init_db()

GENDERS     = ["", "男", "女"]
BLOOD_TYPES = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "未知"]
IMAGE_TYPES = ["X光", "CT", "MRI", "超声", "内窥镜", "病理切片", "其他"]
APP_TITLE   = "病历管理系统"
_DOB_NULL   = QDate(1900, 1, 1)   # 代表「未填写」的哨兵日期

# 影像存储目录
IMAGE_DIR = Path("medical_images")
IMAGE_DIR.mkdir(exist_ok=True)


# ══════════════════════════════════════════════════════════════════════════════
#  图像编辑器对话框
# ══════════════════════════════════════════════════════════════════════════════
class ImageEditorDialog(QDialog):
    def __init__(self, image_path: str, parent=None):
        super().__init__(parent)
        self.image_path = image_path
        
        # 使用医学影像加载器加载图像（支持DICOM、NIFTI等格式）
        pixmap = load_medical_image(image_path, max_width=4096, max_height=4096)
        
        if pixmap is None or pixmap.isNull():
            # 如果医学影像加载失败，尝试直接用QImage加载
            self.original_image = QImage(image_path)
            if self.original_image.isNull():
                # 图像加载完全失败
                QMessageBox.warning(parent, "错误", f"无法加载图像文件：\n{image_path}")
                self.original_image = QImage(100, 100, QImage.Format.Format_RGB888)
                self.original_image.fill(Qt.GlobalColor.gray)
        else:
            # 将QPixmap转换为QImage以便编辑
            self.original_image = pixmap.toImage()
        
        self.edited_image = self.original_image.copy()
        self.temp_image = self.edited_image.copy()
        
        # 绘制状态
        self.draw_mode = None  # None, 'line', 'rect', 'arrow', 'text', 'crop'
        self.drawing = False
        self.start_point = QPoint()
        self.end_point = QPoint()
        self.pen_color = QColor(255, 0, 0)  # 红色
        self.pen_width = 3
        self.crop_rect = None
        
        # 缩放状态
        self.scale_factor = 1.0  # 当前缩放比例
        
        self.setWindowTitle("图像编辑器")
        self.resize(1000, 700)
        self._build_ui()
    
    def _build_ui(self):
        layout = QVBoxLayout(self)
        
        # 工具栏
        toolbar = QHBoxLayout()
        
        # 绘制工具按钮组
        draw_group = QButtonGroup(self)
        self.btn_select = QRadioButton("🖱 选择")
        self.btn_line = QRadioButton("📏 直线")
        self.btn_rect = QRadioButton("⬜ 矩形")
        self.btn_arrow = QRadioButton("➡ 箭头")
        self.btn_text = QRadioButton("📝 文字")
        self.btn_crop = QRadioButton("✂ 裁剪")
        
        self.btn_select.setChecked(True)
        
        for btn in [self.btn_select, self.btn_line, self.btn_rect, self.btn_arrow, self.btn_text, self.btn_crop]:
            draw_group.addButton(btn)
            toolbar.addWidget(btn)
        
        self.btn_select.toggled.connect(lambda: self._set_mode(None))
        self.btn_line.toggled.connect(lambda: self._set_mode('line'))
        self.btn_rect.toggled.connect(lambda: self._set_mode('rect'))
        self.btn_arrow.toggled.connect(lambda: self._set_mode('arrow'))
        self.btn_text.toggled.connect(lambda: self._set_mode('text'))
        self.btn_crop.toggled.connect(lambda: self._set_mode('crop'))
        
        toolbar.addWidget(QLabel(" | "))
        
        # 颜色和粗细
        self.btn_color = QPushButton("🎨 颜色")
        self.btn_color.clicked.connect(self._choose_color)
        toolbar.addWidget(self.btn_color)
        
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 20)
        self.width_spin.setValue(3)
        self.width_spin.setPrefix("粗细: ")
        self.width_spin.valueChanged.connect(lambda v: setattr(self, 'pen_width', v))
        toolbar.addWidget(self.width_spin)
        
        toolbar.addWidget(QLabel(" | "))
        
        # 操作按钮
        self.btn_undo = QPushButton("↶ 撤销")
        self.btn_undo.clicked.connect(self._undo)
        toolbar.addWidget(self.btn_undo)
        
        self.btn_reset = QPushButton("🔄 重置")
        self.btn_reset.clicked.connect(self._reset)
        toolbar.addWidget(self.btn_reset)
        
        toolbar.addWidget(QLabel(" | "))
        
        # 缩放按钮
        self.btn_zoom_in = QPushButton("🔍+ 放大")
        self.btn_zoom_in.clicked.connect(self._zoom_in)
        toolbar.addWidget(self.btn_zoom_in)
        
        self.btn_zoom_out = QPushButton("🔍- 缩小")
        self.btn_zoom_out.clicked.connect(self._zoom_out)
        toolbar.addWidget(self.btn_zoom_out)
        
        self.btn_zoom_fit = QPushButton("📐 适应")
        self.btn_zoom_fit.clicked.connect(self._zoom_fit)
        toolbar.addWidget(self.btn_zoom_fit)
        
        self.zoom_label = QLabel("100%")
        toolbar.addWidget(self.zoom_label)
        
        toolbar.addStretch()
        layout.addLayout(toolbar)
        
        # 图像显示区域
        scroll = QScrollArea()
        scroll.setWidgetResizable(False)  # 不自动调整，让 canvas 保持图像原始大小
        self.canvas = ImageCanvas(self)
        self.canvas.set_scale(self.scale_factor)  # 同步初始缩放比例
        scroll.setWidget(self.canvas)
        layout.addWidget(scroll)
        
        # 底部按钮
        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.accepted.connect(self._save)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)
        
        self._update_canvas()
    
    def _set_mode(self, mode):
        self.draw_mode = mode
        self.canvas.setCursor(Qt.CursorShape.CrossCursor if mode else Qt.CursorShape.ArrowCursor)
    
    def _choose_color(self):
        color = QColorDialog.getColor(self.pen_color, self, "选择颜色")
        if color.isValid():
            self.pen_color = color
    
    def _undo(self):
        self.edited_image = self.original_image.copy()
        self._update_canvas()
    
    def _reset(self):
        self.edited_image = self.original_image.copy()
        self.temp_image = self.edited_image.copy()
        self._update_canvas()
    
    def _zoom_in(self):
        """放大图像"""
        self.scale_factor = min(self.scale_factor * 1.25, 5.0)  # 最大5倍
        self._update_zoom()
    
    def _zoom_out(self):
        """缩小图像"""
        self.scale_factor = max(self.scale_factor / 1.25, 0.1)  # 最小0.1倍
        self._update_zoom()
    
    def _zoom_fit(self):
        """适应窗口大小"""
        self.scale_factor = 1.0
        self._update_zoom()
    
    def _update_zoom(self):
        """更新缩放显示"""
        self.zoom_label.setText(f"{int(self.scale_factor * 100)}%")
        self.canvas.set_scale(self.scale_factor)
        self._update_canvas()
    
    def _update_canvas(self):
        self.canvas.set_image(self.temp_image)
    
    def _save(self):
        # 保存编辑后的图像
        base, ext = os.path.splitext(self.image_path)
        save_path = f"{base}_edited_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"
        
        if self.edited_image.save(save_path):
            QMessageBox.information(self, "成功", f"图像已保存到:\n{save_path}")
            self.accept()
        else:
            QMessageBox.warning(self, "错误", "保存图像失败")


class ImageCanvas(QLabel):
    """可绘制的图像画布"""
    def __init__(self, editor: ImageEditorDialog):
        super().__init__()
        self.editor = editor
        self.setScaledContents(False)
        self.scale_factor = 1.0
        # 不设置对齐方式，使用默认左上角对齐，这样widget坐标直接对应图像坐标
    
    def set_scale(self, scale: float):
        """设置缩放比例"""
        self.scale_factor = scale
    
    def set_image(self, image: QImage):
        if image.isNull():
            return
            
        # 应用缩放
        if abs(self.scale_factor - 1.0) > 0.01:  # 如果缩放比例不是1.0
            original_size = image.size()
            new_width = int(original_size.width() * self.scale_factor)
            new_height = int(original_size.height() * self.scale_factor)
            if new_width > 0 and new_height > 0:
                scaled_image = image.scaled(new_width, new_height, 
                                           Qt.AspectRatioMode.KeepAspectRatio, 
                                           Qt.TransformationMode.SmoothTransformation)
                pixmap = QPixmap.fromImage(scaled_image)
            else:
                pixmap = QPixmap.fromImage(image)
        else:
            pixmap = QPixmap.fromImage(image)
        
        if not pixmap.isNull():
            self.setPixmap(pixmap)
            self.setFixedSize(pixmap.size())
    
    def _screen_to_image_pos(self, screen_pos: QPoint) -> QPoint:
        """将屏幕坐标转换为图像坐标（考虑缩放）"""
        if self.scale_factor == 1.0:
            return screen_pos
        # 缩放后需要转换回原始图像坐标
        return QPoint(int(screen_pos.x() / self.scale_factor),
                     int(screen_pos.y() / self.scale_factor))
    
    def mousePressEvent(self, event):
        if self.editor.draw_mode and event.button() == Qt.MouseButton.LeftButton:
            self.editor.drawing = True
            # 将屏幕坐标转换为图像坐标
            self.editor.start_point = self._screen_to_image_pos(event.pos())
            self.editor.end_point = self._screen_to_image_pos(event.pos())
    
    def mouseMoveEvent(self, event):
        if self.editor.drawing:
            self.editor.end_point = self._screen_to_image_pos(event.pos())
            self._draw_temp()
    
    def mouseReleaseEvent(self, event):
        if self.editor.drawing and event.button() == Qt.MouseButton.LeftButton:
            self.editor.drawing = False
            self.editor.end_point = self._screen_to_image_pos(event.pos())
            self._finalize_drawing()
    
    def _draw_temp(self):
        """在临时图像上绘制预览"""
        self.editor.temp_image = self.editor.edited_image.copy()
        painter = QPainter(self.editor.temp_image)
        painter.setPen(QPen(self.editor.pen_color, self.editor.pen_width))
        
        start = self.editor.start_point
        end = self.editor.end_point
        
        if self.editor.draw_mode == 'line':
            painter.drawLine(start, end)
        elif self.editor.draw_mode == 'rect':
            painter.drawRect(QRect(start, end))
        elif self.editor.draw_mode == 'arrow':
            self._draw_arrow(painter, start, end)
        elif self.editor.draw_mode == 'crop':
            painter.setPen(QPen(QColor(0, 0, 255), 2, Qt.PenStyle.DashLine))
            painter.drawRect(QRect(start, end))
        
        painter.end()
        self.editor._update_canvas()
    
    def _finalize_drawing(self):
        """完成绘制，应用到编辑图像"""
        if self.editor.draw_mode == 'crop':
            # 执行裁剪
            rect = QRect(self.editor.start_point, self.editor.end_point).normalized()
            if rect.width() > 10 and rect.height() > 10:
                self.editor.edited_image = self.editor.edited_image.copy(rect)
                self.editor.temp_image = self.editor.edited_image.copy()
                QMessageBox.information(self, "裁剪完成", "图像已裁剪")
        elif self.editor.draw_mode == 'text':
            # 添加文字
            text, ok = QInputDialog.getText(self, "添加文字", "请输入文字:")
            if ok and text:
                painter = QPainter(self.editor.edited_image)
                painter.setPen(QPen(self.editor.pen_color, self.editor.pen_width))
                font = painter.font()
                font.setPointSize(14)
                painter.setFont(font)
                painter.drawText(self.editor.start_point, text)
                painter.end()
                self.editor.temp_image = self.editor.edited_image.copy()
        else:
            # 应用其他绘制
            self.editor.edited_image = self.editor.temp_image.copy()
        
        self.editor._update_canvas()
    
    def _draw_arrow(self, painter: QPainter, start: QPoint, end: QPoint):
        """绘制箭头"""
        painter.drawLine(start, end)
        
        # 计算箭头头部
        import math
        angle = math.atan2(end.y() - start.y(), end.x() - start.x())
        arrow_size = 15
        
        angle1 = angle + math.pi * 5 / 6
        angle2 = angle - math.pi * 5 / 6
        
        p1 = QPoint(int(end.x() + arrow_size * math.cos(angle1)),
                   int(end.y() + arrow_size * math.sin(angle1)))
        p2 = QPoint(int(end.x() + arrow_size * math.cos(angle2)),
                   int(end.y() + arrow_size * math.sin(angle2)))
        
        painter.drawLine(end, p1)
        painter.drawLine(end, p2)


# ══════════════════════════════════════════════════════════════════════════════
#  日志浏览对话框
# ══════════════════════════════════════════════════════════════════════════════
class LogDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("操作日志")
        self.resize(720, 480)
        layout = QVBoxLayout(self)

        self.text = QTextEdit(readOnly=True)
        self.text.setFont(QFont("Consolas", 9))
        layout.addWidget(self.text)

        btn = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btn.rejected.connect(self.reject)
        layout.addWidget(btn)

        self._load()

    def _load(self):
        lines = tail_logs(300)
        chunks = []
        for line in lines:
            try:
                chunks.append(json.dumps(json.loads(line), ensure_ascii=False, indent=2))
            except Exception:
                chunks.append(line)
        self.text.setPlainText("\n─────────────────────\n".join(chunks))
        # 滚动到最新
        cursor = self.text.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.text.setTextCursor(cursor)


# ══════════════════════════════════════════════════════════════════════════════
#  右侧病人详情表单
# ══════════════════════════════════════════════════════════════════════════════
class PatientForm(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    # ── 构建界面 ──────────────────────────────────────────────────────────────
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)

        # UID 只读行
        uid_row = QHBoxLayout()
        uid_row.addWidget(QLabel("病案号 UID："))
        self.uid_label = QLabel("—")
        self.uid_label.setFont(QFont("Consolas", 10))
        self.uid_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        uid_row.addWidget(self.uid_label)
        uid_row.addStretch()
        root.addLayout(uid_row)

        tabs = QTabWidget()
        root.addWidget(tabs)

        # ── Tab 1：基本信息 ────────────────────────────────────────────────
        t1 = QWidget()
        f1 = QFormLayout(t1)
        f1.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.name       = QLineEdit(); self.name.setPlaceholderText("必填")
        self.gender     = QComboBox();  self.gender.addItems(GENDERS)
        self.dob        = QDateEdit();  self.dob.setCalendarPopup(True)
        self.dob.setSpecialValueText("未填写"); self.dob.setDate(_DOB_NULL)
        self.dob.setDateRange(QDate(1900, 1, 1), QDate(2100, 12, 31))
        self.id_number  = QLineEdit(); self.id_number.setMaxLength(18)
        f1.addRow("姓名 *", self.name)
        f1.addRow("性别",   self.gender)
        f1.addRow("出生日期", self.dob)
        f1.addRow("身份证号", self.id_number)
        tabs.addTab(t1, "基本信息")

        # ── Tab 2：联系方式 ────────────────────────────────────────────────
        t2 = QWidget()
        f2 = QFormLayout(t2)
        self.phone             = QLineEdit()
        self.emergency_contact = QLineEdit(); self.emergency_contact.setPlaceholderText("姓名 / 关系 / 电话")
        f2.addRow("手机号",     self.phone)
        f2.addRow("紧急联系人", self.emergency_contact)
        tabs.addTab(t2, "联系方式")

        # ── Tab 3：物理属性 ────────────────────────────────────────────────
        t3 = QWidget()
        f3 = QFormLayout(t3)
        self.blood_type = QComboBox(); self.blood_type.addItems(BLOOD_TYPES)
        self.height_cm  = QDoubleSpinBox()
        self.height_cm.setRange(0, 300); self.height_cm.setSuffix(" cm")
        self.height_cm.setSpecialValueText("未填写"); self.height_cm.setSingleStep(0.5)
        self.weight_kg  = QDoubleSpinBox()
        self.weight_kg.setRange(0, 500); self.weight_kg.setSuffix(" kg")
        self.weight_kg.setSpecialValueText("未填写"); self.weight_kg.setSingleStep(0.5)
        f3.addRow("血型", self.blood_type)
        f3.addRow("身高", self.height_cm)
        f3.addRow("体重", self.weight_kg)
        tabs.addTab(t3, "物理属性")

        # ── Tab 4：病史 / 主诉 ─────────────────────────────────────────────
        t4 = QWidget()
        f4 = QFormLayout(t4)
        f4.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.allergies       = QTextEdit(); self.allergies.setFixedHeight(72)
        self.medical_history = QTextEdit(); self.medical_history.setFixedHeight(72)
        self.chief_complaint = QTextEdit(); self.chief_complaint.setFixedHeight(60)
        self.hopi            = QTextEdit()  # history of present illness
        f4.addRow("过敏史",   self.allergies)
        f4.addRow("既往病史", self.medical_history)
        f4.addRow("主诉",     self.chief_complaint)
        f4.addRow("现病史",   self.hopi)
        tabs.addTab(t4, "病史 / 主诉")

        # ── Tab 5：生命体征 / 诊断 ─────────────────────────────────────────
        t5 = QWidget()
        f5 = QFormLayout(t5)
        f5.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.blood_pressure = QLineEdit(); self.blood_pressure.setPlaceholderText("例：120/80 mmHg")
        self.heart_rate     = QSpinBox()
        self.heart_rate.setRange(0, 300); self.heart_rate.setSuffix(" bpm")
        self.heart_rate.setSpecialValueText("未填写")
        self.diagnosis      = QTextEdit(); self.diagnosis.setFixedHeight(80)
        self.treatment_plan = QTextEdit()
        f5.addRow("血压",     self.blood_pressure)
        f5.addRow("心率",     self.heart_rate)
        f5.addRow("诊断",     self.diagnosis)
        f5.addRow("处理方案", self.treatment_plan)
        tabs.addTab(t5, "生命体征 / 诊断")

    # ── 加载 / 读取数据 ───────────────────────────────────────────────────────
    def load(self, patient: Optional[Patient]):
        """从 ORM 对象填充表单（None 则清空）。"""
        if patient is None:
            self._clear()
            return

        self.uid_label.setText(patient.uid)
        self.name.setText(patient.name or "")
        self.gender.setCurrentText(patient.gender or "")

        if patient.dob:
            d = patient.dob if isinstance(patient.dob, date) else date.fromisoformat(str(patient.dob))
            self.dob.setDate(QDate(d.year, d.month, d.day))
        else:
            self.dob.setDate(_DOB_NULL)

        self.id_number.setText(patient.id_number or "")
        self.phone.setText(patient.phone or "")
        self.emergency_contact.setText(patient.emergency_contact or "")
        self.blood_type.setCurrentText(patient.blood_type or "")
        self.height_cm.setValue(patient.height_cm or 0.0)
        self.weight_kg.setValue(patient.weight_kg or 0.0)
        self.allergies.setPlainText(patient.allergies or "")
        self.medical_history.setPlainText(patient.medical_history or "")
        self.chief_complaint.setPlainText(patient.chief_complaint or "")
        self.hopi.setPlainText(patient.history_of_present_illness or "")
        self.blood_pressure.setText(patient.blood_pressure or "")
        self.heart_rate.setValue(patient.heart_rate or 0)
        self.diagnosis.setPlainText(patient.diagnosis or "")
        self.treatment_plan.setPlainText(patient.treatment_plan or "")

    def dump(self) -> dict:
        """将表单值收集为字典。"""
        dob_val = None
        qd = self.dob.date()
        if qd != _DOB_NULL:
            dob_val = date(qd.year(), qd.month(), qd.day())

        return dict(
            name                     = self.name.text().strip(),
            gender                   = self.gender.currentText() or None,
            dob                      = dob_val,
            id_number                = self.id_number.text().strip() or None,
            phone                    = self.phone.text().strip() or None,
            emergency_contact        = self.emergency_contact.text().strip() or None,
            blood_type               = self.blood_type.currentText() or None,
            height_cm                = self.height_cm.value() or None,
            weight_kg                = self.weight_kg.value() or None,
            allergies                = self.allergies.toPlainText().strip() or None,
            medical_history          = self.medical_history.toPlainText().strip() or None,
            chief_complaint          = self.chief_complaint.toPlainText().strip() or None,
            history_of_present_illness = self.hopi.toPlainText().strip() or None,
            blood_pressure           = self.blood_pressure.text().strip() or None,
            heart_rate               = self.heart_rate.value() or None,
            diagnosis                = self.diagnosis.toPlainText().strip() or None,
            treatment_plan           = self.treatment_plan.toPlainText().strip() or None,
        )

    def _clear(self):
        self.uid_label.setText("—")
        self.name.clear()
        self.gender.setCurrentIndex(0)
        self.dob.setDate(_DOB_NULL)
        self.id_number.clear()
        self.phone.clear()
        self.emergency_contact.clear()
        self.blood_type.setCurrentIndex(0)
        self.height_cm.setValue(0)
        self.weight_kg.setValue(0)
        self.allergies.clear()
        self.medical_history.clear()
        self.chief_complaint.clear()
        self.hopi.clear()
        self.blood_pressure.clear()
        self.heart_rate.setValue(0)
        self.diagnosis.clear()
        self.treatment_plan.clear()


# ══════════════════════════════════════════════════════════════════════════════
#  影像资料管理面板
# ══════════════════════════════════════════════════════════════════════════════
class ImagePanel(QWidget):
    """管理病人的医学影像资料"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_patient_uid: Optional[str] = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)

        # 顶部工具栏
        toolbar = QHBoxLayout()
        self.add_btn = QPushButton("📁 添加影像")
        self.add_btn.clicked.connect(self._add_image)
        self.edit_btn = QPushButton("✏️ 编辑影像")
        self.edit_btn.clicked.connect(self._edit_image)
        self.view_btn = QPushButton("👁 查看大图")
        self.view_btn.clicked.connect(self._view_image)
        self.delete_btn = QPushButton("🗑 删除影像")
        self.delete_btn.clicked.connect(self._delete_image)
        toolbar.addWidget(self.add_btn)
        toolbar.addWidget(self.edit_btn)
        toolbar.addWidget(self.view_btn)
        toolbar.addWidget(self.delete_btn)
        toolbar.addStretch()
        layout.addLayout(toolbar)

        # 影像列表和详情分栏
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 左侧：影像列表
        self.image_list = QListWidget()
        self.image_list.currentItemChanged.connect(self._on_image_selected)
        self.image_list.setMaximumWidth(200)
        splitter.addWidget(self.image_list)

        # 右侧：影像详情
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        
        # 影像预览
        preview_group = QGroupBox("影像预览")
        preview_layout = QVBoxLayout(preview_group)
        self.image_label = QLabel("未选择影像")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(400, 400)
        self.image_label.setStyleSheet("background-color: #f0f0f0; border: 1px solid #ccc;")
        self.image_label.setScaledContents(False)
        preview_layout.addWidget(self.image_label)
        right_layout.addWidget(preview_group)

        # 影像信息表单
        info_group = QGroupBox("影像信息")
        info_layout = QFormLayout(info_group)
        self.img_type = QComboBox()
        self.img_type.addItems(IMAGE_TYPES)
        self.exam_date = QDateEdit()
        self.exam_date.setCalendarPopup(True)
        self.exam_date.setDate(QDate.currentDate())
        self.description = QLineEdit()
        self.doctor_notes = QTextEdit()
        self.doctor_notes.setMaximumHeight(80)
        info_layout.addRow("影像类型:", self.img_type)
        info_layout.addRow("检查日期:", self.exam_date)
        info_layout.addRow("描述:", self.description)
        info_layout.addRow("医生备注:", self.doctor_notes)
        
        # 保存按钮
        save_btn = QPushButton("💾 保存影像信息")
        save_btn.clicked.connect(self._save_image_info)
        info_layout.addRow("", save_btn)
        
        right_layout.addWidget(info_group)
        splitter.addWidget(right_panel)
        
        layout.addWidget(splitter)
        splitter.setStretchFactor(1, 1)

        self._update_buttons()

    def load_patient(self, patient_uid: Optional[str]):
        """加载指定病人的影像列表"""
        self._current_patient_uid = patient_uid
        self.image_list.clear()
        self.image_label.clear()
        self.image_label.setText("未选择影像")
        
        if not patient_uid:
            self._update_buttons()
            return
        
        with Session(engine) as s:
            images = s.exec(
                select(MedicalImage)
                .where(MedicalImage.patient_uid == patient_uid)
                .order_by(desc(MedicalImage.exam_date))
            ).all()
            
            for img in images:
                date_str = img.exam_date.strftime("%Y-%m-%d") if img.exam_date else "未知日期"
                item = QListWidgetItem(f"{img.image_type} - {date_str}")
                item.setData(Qt.ItemDataRole.UserRole, img.id)
                self.image_list.addItem(item)
        
        self._update_buttons()  # 加载完成后更新按钮状态

    def _add_image(self):
        """添加新影像"""
        if not self._current_patient_uid:
            QMessageBox.warning(self, "提示", "请先选择病人")
            return
        
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择影像文件", "",
            get_format_description()
        )
        
        if not file_path:
            return
        
        # 复制文件到影像目录
        src = Path(file_path)
        dest_dir = IMAGE_DIR / self._current_patient_uid
        dest_dir.mkdir(exist_ok=True)
        dest = dest_dir / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{src.name}"
        shutil.copy2(src, dest)
        
        # 保存到数据库
        with Session(engine) as s:
            img = MedicalImage(
                patient_uid=self._current_patient_uid,
                image_type=self.img_type.currentText(),
                file_path=str(dest),
                exam_date=date.today(),
                description=self.description.text() or None,
                doctor_notes=self.doctor_notes.toPlainText() or None,
            )
            s.add(img)
            s.commit()
        
        save_log("ADD_IMAGE", self._current_patient_uid, {"file": src.name})
        self.load_patient(self._current_patient_uid)
        QMessageBox.information(self, "成功", "影像已添加")

    def _on_image_selected(self, current: QListWidgetItem, _prev):
        """选择影像时显示预览和详情"""
        self._update_buttons()  # 更新按钮状态
        
        if not current:
            return
        
        img_id = current.data(Qt.ItemDataRole.UserRole)
        with Session(engine) as s:
            img = s.get(MedicalImage, img_id)
            if not img:
                return
            
            # 显示影像
            if os.path.exists(img.file_path):
                pixmap = load_medical_image(
                    img.file_path,
                    max_width=self.image_label.width(),
                    max_height=self.image_label.height()
                )
                if pixmap:
                    self.image_label.setPixmap(pixmap)
                else:
                    self.image_label.setText("无法加载影像\n(不支持的格式或文件损坏)")
            else:
                self.image_label.setText("影像文件不存在")
            
            # 填充表单
            self.img_type.setCurrentText(img.image_type)
            if img.exam_date:
                qd = QDate(img.exam_date.year, img.exam_date.month, img.exam_date.day)
                self.exam_date.setDate(qd)
            self.description.setText(img.description or "")
            self.doctor_notes.setPlainText(img.doctor_notes or "")

    def _save_image_info(self):
        """保存当前影像的信息"""
        current = self.image_list.currentItem()
        if not current:
            QMessageBox.warning(self, "提示", "请先选择要修改的影像")
            return
        
        img_id = current.data(Qt.ItemDataRole.UserRole)
        with Session(engine) as s:
            img = s.get(MedicalImage, img_id)
            if img:
                img.image_type = self.img_type.currentText()
                qd = self.exam_date.date()
                img.exam_date = date(qd.year(), qd.month(), qd.day())
                img.description = self.description.text() or None
                img.doctor_notes = self.doctor_notes.toPlainText() or None
                s.add(img)
                s.commit()
        
        save_log("UPDATE_IMAGE", self._current_patient_uid, {"image_id": img_id})
        self.load_patient(self._current_patient_uid)
        QMessageBox.information(self, "成功", "影像信息已更新")

    def _view_image(self):
        """在外部查看器中打开影像"""
        current = self.image_list.currentItem()
        if not current:
            return
        
        img_id = current.data(Qt.ItemDataRole.UserRole)
        with Session(engine) as s:
            img = s.get(MedicalImage, img_id)
            if img and os.path.exists(img.file_path):
                os.startfile(img.file_path)  # Windows
                # 在Linux/Mac上使用: subprocess.run(["xdg-open", img.file_path])

    def _edit_image(self):
        """编辑选中的影像"""
        current = self.image_list.currentItem()
        if not current:
            QMessageBox.warning(self, "提示", "请先选择要编辑的影像")
            return
        
        img_id = current.data(Qt.ItemDataRole.UserRole)
        with Session(engine) as s:
            img = s.get(MedicalImage, img_id)
            if not img:
                return
            
            if not os.path.exists(img.file_path):
                QMessageBox.warning(self, "错误", "影像文件不存在")
                return
            
            # 打开编辑器
            editor = ImageEditorDialog(img.file_path, self)
            if editor.exec():
                # 编辑成功，重新加载
                self.load_patient(self._current_patient_uid)
                save_log("EDIT_IMAGE", self._current_patient_uid, {"image_id": img_id})

    def _delete_image(self):
        """删除选中的影像"""
        current = self.image_list.currentItem()
        if not current:
            return
        
        reply = QMessageBox.question(
            self, "确认删除",
            "确定删除这张影像吗？文件也将被删除。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply != QMessageBox.StandardButton.Yes:
            return
        
        img_id = current.data(Qt.ItemDataRole.UserRole)
        with Session(engine) as s:
            img = s.get(MedicalImage, img_id)
            if img:
                # 删除文件
                if os.path.exists(img.file_path):
                    try:
                        os.remove(img.file_path)
                    except Exception as e:
                        QMessageBox.warning(self, "警告", f"文件删除失败: {e}")
                
                # 从数据库删除
                s.delete(img)
                s.commit()
        
        save_log("DELETE_IMAGE", self._current_patient_uid, {"image_id": img_id})
        self.load_patient(self._current_patient_uid)

    def _update_buttons(self):
        """更新按钮状态"""
        has_patient = self._current_patient_uid is not None
        has_selection = self.image_list.currentItem() is not None
        
        self.add_btn.setEnabled(has_patient)
        self.edit_btn.setEnabled(has_selection)
        self.view_btn.setEnabled(has_selection)
        self.delete_btn.setEnabled(has_selection)


# ══════════════════════════════════════════════════════════════════════════════
#  主窗口
# ══════════════════════════════════════════════════════════════════════════════
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        self.resize(1120, 720)
        self._current_uid: Optional[str] = None

        self._build_toolbar()
        self._build_central()
        self.setStatusBar(QStatusBar())
        self._refresh_list()

    # ── 构建 UI ───────────────────────────────────────────────────────────────
    def _build_toolbar(self):
        tb = QToolBar("主工具栏")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(tb)

        def act(label, shortcut, slot):
            a = QAction(label, self)
            if shortcut:
                a.setShortcut(shortcut)
            a.triggered.connect(slot)
            tb.addAction(a)
            return a

        act("＋ 新建",   "Ctrl+N", self._new_patient)
        act("💾 保存",   "Ctrl+S", self._save_patient)
        act("🗑 删除",   "Delete", self._delete_patient)
        tb.addSeparator()
        act("� 导出数据", "Ctrl+E", self._export_data)
        act("📂 导入数据", "Ctrl+I", self._import_data)
        act("☁️ 云端同步", None, self._cloud_sync)
        tb.addSeparator()
        act("�📋 操作日志", None,   self._show_logs)

    def _build_central(self):
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.setCentralWidget(splitter)

        # 左：搜索框 + 病人列表
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("搜索姓名 / UID …")
        self.search_box.textChanged.connect(self._on_search)
        lv.addWidget(self.search_box)
        self.patient_list = QListWidget()
        self.patient_list.currentItemChanged.connect(self._on_select)
        lv.addWidget(self.patient_list)
        left.setMinimumWidth(210)
        left.setMaximumWidth(270)
        splitter.addWidget(left)

        # 右：Tab页面（病历信息 + 影像资料）
        self.right_tabs = QTabWidget()
        self.form = PatientForm()
        self.image_panel = ImagePanel()
        self.right_tabs.addTab(self.form, "📋 病历信息")
        self.right_tabs.addTab(self.image_panel, "🩻 影像资料")
        splitter.addWidget(self.right_tabs)
        splitter.setStretchFactor(1, 1)

    # ── 数据刷新 ──────────────────────────────────────────────────────────────
    def _refresh_list(self, keep_uid: Optional[str] = None):
        kw = self.search_box.text().strip().lower()
        with Session(engine) as s:
            patients = s.exec(select(Patient).order_by(Patient.name)).all()

        if kw:
            patients = [p for p in patients if kw in p.name.lower() or kw in p.uid.lower()]

        self.patient_list.blockSignals(True)
        self.patient_list.clear()
        restore_idx = None
        for i, p in enumerate(patients):
            item = QListWidgetItem(f"{p.name}\n[{p.uid[:8]}]")
            item.setData(Qt.ItemDataRole.UserRole, p.uid)
            self.patient_list.addItem(item)
            if p.uid == keep_uid:
                restore_idx = i
        self.patient_list.blockSignals(False)

        if restore_idx is not None:
            self.patient_list.setCurrentRow(restore_idx)
        elif self.patient_list.count() > 0:
            self.patient_list.setCurrentRow(0)
        else:
            self.form.load(None)
            self.image_panel.load_patient(None)  # 清空影像面板
            self._current_uid = None

        total = self.patient_list.count()
        suffix = f' | 筛选："{kw}"' if kw else ""
        self.statusBar().showMessage(f"共 {total} 条记录{suffix}")

    def _on_select(self, current: QListWidgetItem, _prev):
        if current is None:
            return
        uid = current.data(Qt.ItemDataRole.UserRole)
        self._current_uid = uid
        with Session(engine) as s:
            patient = s.exec(select(Patient).where(Patient.uid == uid)).first()
        self.form.load(patient)
        self.image_panel.load_patient(uid)  # 同时加载影像资料

    def _on_search(self):
        self._refresh_list(keep_uid=self._current_uid)

    # ── 工具栏动作 ────────────────────────────────────────────────────────────
    def _new_patient(self):
        self.patient_list.clearSelection()
        self._current_uid = None
        self.form.load(None)
        self.image_panel.load_patient(None)  # 清空影像面板
        self.form.name.setFocus()
        self.right_tabs.setCurrentIndex(0)  # 切换到病历信息Tab
        self.statusBar().showMessage("新建病人 — 填写信息后按 Ctrl+S 保存")

    def _save_patient(self):
        data = self.form.dump()
        if not data["name"]:
            QMessageBox.warning(self, "提示", "姓名不能为空")
            return

        with Session(engine) as s:
            if self._current_uid is None:
                # 新建
                patient = Patient(**data)
                s.add(patient)
                s.commit()
                s.refresh(patient)
                uid = patient.uid
                save_log("CREATE", uid, {k: str(v) for k, v in data.items() if v is not None})
                self.statusBar().showMessage(f"✔ 已创建  UID: {uid}")
            else:
                # 更新
                uid = self._current_uid
                patient = s.exec(select(Patient).where(Patient.uid == uid)).first()
                for k, v in data.items():
                    setattr(patient, k, v)
                s.add(patient)
                s.commit()
                save_log("UPDATE", uid, {k: str(v) for k, v in data.items() if v is not None})
                self.statusBar().showMessage(f"✔ 已保存  UID: {uid}")

        self._refresh_list(keep_uid=uid)

    def _delete_patient(self):
        if self._current_uid is None:
            return
        with Session(engine) as s:
            patient = s.exec(select(Patient).where(Patient.uid == self._current_uid)).first()
            if patient is None:
                return
            name, uid = patient.name, patient.uid

        reply = QMessageBox.question(
            self, "确认删除",
            f"确定删除病人「{name}」的所有记录？\nUID: {uid}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        with Session(engine) as s:
            patient = s.exec(select(Patient).where(Patient.uid == uid)).first()
            s.delete(patient)
            s.commit()

        save_log("DELETE", uid, {"name": name})
        self._current_uid = None
        self._refresh_list()
        self.statusBar().showMessage(f"✔ 已删除  UID: {uid}")

    def _show_logs(self):
        LogDialog(self).exec()
    
    # ── 数据备份与同步 ──────────────────────────────────────────────────────────────
    def _export_data(self):
        """导出所有病人数据到本地文件"""
        try:
            with Session(engine) as s:
                data = export_patient_data(s)
            
            if not data or data.get("total_patients", 0) == 0:
                QMessageBox.warning(self, "提示", "没有病人数据可导出")
                return
            
            # 保存到本地文件
            filepath = save_backup_to_file(data)
            
            QMessageBox.information(
                self, 
                "导出成功", 
                f"已导出 {data['total_patients']} 位病人的数据\n\n保存位置：{filepath}"
            )
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"导出数据失败：{str(e)}")
    
    def _import_data(self):
        """从本地文件导入病人数据"""
        filepath, _ = QFileDialog.getOpenFileName(
            self,
            "选择备份文件",
            str(Path("backups")),
            "JSON文件 (*.json)"
        )
        
        if not filepath:
            return
        
        try:
            # 读取备份数据
            data = load_backup_from_file(filepath)
            
            # 确认导入
            reply = QMessageBox.question(
                self,
                "确认导入",
                f"将导入 {data.get('total_patients', 0)} 位病人的数据\n\n"
                f"备份时间：{data.get('export_time', '未知')}\n\n"
                f"是否覆盖已存在的病人数据？\n"
                f"点击'Yes'覆盖，'No'跳过重复项",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            
            if reply == QMessageBox.StandardButton.Cancel:
                return
            
            overwrite = (reply == QMessageBox.StandardButton.Yes)
            
            with Session(engine) as s:
                imported, skipped = import_patient_data(s, data, overwrite)
            
            QMessageBox.information(
                self,
                "导入完成",
                f"导入成功：{imported} 位病人\n跳过：{skipped} 位病人"
            )
            
            # 刷新列表
            self._refresh_list()
            
        except Exception as e:
            QMessageBox.critical(self, "错误", f"导入数据失败：{str(e)}")
    
    def _cloud_sync(self):
        """云端同步功能（TODO）"""
        # 初始化云端同步API
        cloud_api = CloudSyncAPI()
        
        if not cloud_api.enabled:
            QMessageBox.information(
                self,
                "云端同步",
                "云端同步功能尚未配置\n\n"
                "TODO：\n"
                "1. 配置云端 API 地址\n"
                "2. 设置 API 密钥\n"
                "3. 实现上传/下载接口\n\n"
                "请参考 backup.py 中的 CloudSyncAPI 类"
            )
            return
        
        # TODO: 当API可用时，实现实际的同步逻辑
        # 例如：
        # with Session(engine) as s:
        #     data = export_patient_data(s)
        #     success = cloud_api.upload_backup(data)
        #     if success:
        #         QMessageBox.information(self, "成功", "数据已同步到云端")


# ══════════════════════════════════════════════════════════════════════════════
#  程序入口
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    
    # 应用灰色主题样式表
    qss = """
    /* 主窗口和基础样式 */
    QMainWindow, QDialog {
        background-color: #2b2b2b;
        color: #e0e0e0;
    }
    
    QWidget {
        background-color: #2b2b2b;
        color: #e0e0e0;
        font-family: "Microsoft YaHei UI", "Segoe UI", Arial;
        font-size: 10pt;
    }
    
    /* 工具栏 */
    QToolBar {
        background-color: #3c3c3c;
        border: none;
        spacing: 8px;
        padding: 6px;
    }
    
    QToolBar::separator {
        background-color: #555555;
        width: 1px;
        margin: 4px 6px;
    }
    
    /* 状态栏 */
    QStatusBar {
        background-color: #3c3c3c;
        color: #b0b0b0;
        border-top: 1px solid #555555;
    }
    
    /* 按钮 */
    QPushButton, QToolButton {
        background-color: #404040;
        color: #e0e0e0;
        border: 1px solid #555555;
        border-radius: 4px;
        padding: 6px 16px;
        min-height: 24px;
    }
    
    QPushButton:hover, QToolButton:hover {
        background-color: #4a4a4a;
        border-color: #666666;
    }
    
    QPushButton:pressed, QToolButton:pressed {
        background-color: #353535;
    }
    
    QPushButton:disabled, QToolButton:disabled {
        background-color: #333333;
        color: #777777;
        border-color: #444444;
    }
    
    /* 输入框 */
    QLineEdit, QTextEdit, QPlainTextEdit {
        background-color: #353535;
        color: #e0e0e0;
        border: 1px solid #555555;
        border-radius: 3px;
        padding: 5px;
        selection-background-color: #4a6fa5;
    }
    
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
        border-color: #5a8cc9;
        background-color: #3a3a3a;
    }
    
    QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {
        background-color: #2e2e2e;
        color: #777777;
    }
    
    /* 下拉框 */
    QComboBox {
        background-color: #404040;
        color: #e0e0e0;
        border: 1px solid #555555;
        border-radius: 3px;
        padding: 5px 8px;
        min-height: 24px;
    }
    
    QComboBox:hover {
        background-color: #4a4a4a;
        border-color: #666666;
    }
    
    QComboBox:on {
        background-color: #353535;
    }
    
    QComboBox::drop-down {
        border: none;
        width: 20px;
    }
    
    QComboBox::down-arrow {
        image: none;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid #b0b0b0;
        margin-right: 5px;
    }
    
    QComboBox QAbstractItemView {
        background-color: #3c3c3c;
        color: #e0e0e0;
        border: 1px solid #555555;
        selection-background-color: #4a6fa5;
        outline: none;
    }
    
    /* 日期编辑器 */
    QDateEdit {
        background-color: #404040;
        color: #e0e0e0;
        border: 1px solid #555555;
        border-radius: 3px;
        padding: 5px 8px;
        min-height: 24px;
    }
    
    QDateEdit:hover {
        background-color: #4a4a4a;
        border-color: #666666;
    }
    
    QDateEdit::drop-down {
        border: none;
        width: 20px;
    }
    
    QDateEdit::down-arrow {
        image: none;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid #b0b0b0;
        margin-right: 5px;
    }
    
    QCalendarWidget {
        background-color: #3c3c3c;
        color: #e0e0e0;
    }
    
    QCalendarWidget QToolButton {
        background-color: #404040;
        border: none;
        border-radius: 3px;
        padding: 5px;
    }
    
    QCalendarWidget QMenu {
        background-color: #3c3c3c;
        color: #e0e0e0;
    }
    
    QCalendarWidget QSpinBox {
        background-color: #404040;
        color: #e0e0e0;
        border: 1px solid #555555;
    }
    
    QCalendarWidget QAbstractItemView {
        background-color: #353535;
        color: #e0e0e0;
        selection-background-color: #4a6fa5;
    }
    
    /* 数字输入框 */
    QSpinBox, QDoubleSpinBox {
        background-color: #404040;
        color: #e0e0e0;
        border: 1px solid #555555;
        border-radius: 3px;
        padding: 5px 8px;
        min-height: 24px;
    }
    
    QSpinBox:hover, QDoubleSpinBox:hover {
        background-color: #4a4a4a;
        border-color: #666666;
    }
    
    QSpinBox::up-button, QDoubleSpinBox::up-button,
    QSpinBox::down-button, QDoubleSpinBox::down-button {
        background-color: #404040;
        border: none;
        width: 16px;
    }
    
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
        background-color: #4a4a4a;
    }
    
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
        image: none;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-bottom: 5px solid #b0b0b0;
    }
    
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
        image: none;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid #b0b0b0;
    }
    
    /* 列表控件 */
    QListWidget {
        background-color: #353535;
        color: #e0e0e0;
        border: 1px solid #555555;
        border-radius: 3px;
        outline: none;
    }
    
    QListWidget::item {
        padding: 8px;
        border-radius: 3px;
        margin: 2px;
    }
    
    QListWidget::item:hover {
        background-color: #404040;
    }
    
    QListWidget::item:selected {
        background-color: #4a6fa5;
        color: #ffffff;
    }
    
    /* 标签页 */
    QTabWidget::pane {
        border: 1px solid #555555;
        background-color: #2b2b2b;
        border-radius: 3px;
        top: -1px;
    }
    
    QTabBar::tab {
        background-color: #3c3c3c;
        color: #b0b0b0;
        padding: 8px 16px;
        border: 1px solid #555555;
        border-bottom: none;
        margin-right: 2px;
        border-top-left-radius: 4px;
        border-top-right-radius: 4px;
    }
    
    QTabBar::tab:hover {
        background-color: #454545;
        color: #d0d0d0;
    }
    
    QTabBar::tab:selected {
        background-color: #2b2b2b;
        color: #e0e0e0;
        border-bottom: 2px solid #5a8cc9;
    }
    
    /* 分组框 */
    QGroupBox {
        border: 1px solid #555555;
        border-radius: 4px;
        margin-top: 12px;
        padding-top: 8px;
        color: #d0d0d0;
        font-weight: bold;
    }
    
    QGroupBox::title {
        subcontrol-origin: margin;
        subcontrol-position: top left;
        padding: 0 8px;
        color: #b0b0b0;
    }
    
    /* 标签 */
    QLabel {
        background-color: transparent;
        color: #d0d0d0;
    }
    
    /* 滚动条 */
    QScrollBar:vertical {
        background-color: #2b2b2b;
        width: 12px;
        border: none;
    }
    
    QScrollBar::handle:vertical {
        background-color: #555555;
        border-radius: 6px;
        min-height: 30px;
    }
    
    QScrollBar::handle:vertical:hover {
        background-color: #666666;
    }
    
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0px;
    }
    
    QScrollBar:horizontal {
        background-color: #2b2b2b;
        height: 12px;
        border: none;
    }
    
    QScrollBar::handle:horizontal {
        background-color: #555555;
        border-radius: 6px;
        min-width: 30px;
    }
    
    QScrollBar::handle:horizontal:hover {
        background-color: #666666;
    }
    
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
        width: 0px;
    }
    
    /* 分割器 */
    QSplitter::handle {
        background-color: #3c3c3c;
        border: 1px solid #555555;
    }
    
    QSplitter::handle:horizontal {
        width: 3px;
    }
    
    QSplitter::handle:vertical {
        height: 3px;
    }
    
    QSplitter::handle:hover {
        background-color: #4a6fa5;
    }
    
    /* 消息框 */
    QMessageBox {
        background-color: #2b2b2b;
        color: #e0e0e0;
    }
    
    QMessageBox QPushButton {
        min-width: 80px;
    }
    
    /* 对话框按钮 */
    QDialogButtonBox QPushButton {
        min-width: 80px;
    }
    
    /* 单选按钮 */
    QRadioButton {
        color: #d0d0d0;
        spacing: 6px;
    }
    
    QRadioButton::indicator {
        width: 16px;
        height: 16px;
        border-radius: 8px;
        border: 2px solid #555555;
        background-color: #353535;
    }
    
    QRadioButton::indicator:hover {
        border-color: #666666;
        background-color: #3a3a3a;
    }
    
    QRadioButton::indicator:checked {
        border-color: #5a8cc9;
        background-color: #5a8cc9;
    }
    
    /* 滚动区域 */
    QScrollArea {
        border: 1px solid #555555;
        border-radius: 3px;
        background-color: #2b2b2b;
    }
    
    /* 菜单 */
    QMenu {
        background-color: #3c3c3c;
        color: #e0e0e0;
        border: 1px solid #555555;
    }
    
    QMenu::item {
        padding: 6px 24px;
    }
    
    QMenu::item:selected {
        background-color: #4a6fa5;
    }
    
    QMenu::separator {
        height: 1px;
        background-color: #555555;
        margin: 4px 0;
    }
    """
    
    app.setStyleSheet(qss)
    
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
