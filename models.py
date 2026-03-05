from sqlmodel import SQLModel, Field, Relationship
from typing import Optional, List
from datetime import date, datetime
import uuid


class PatientBase(SQLModel):
    name: str
    gender: Optional[str] = None
    dob: Optional[date] = None
    id_number: Optional[str] = None
    phone: Optional[str] = None
    emergency_contact: Optional[str] = None
    blood_type: Optional[str] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    allergies: Optional[str] = None
    medical_history: Optional[str] = None
    chief_complaint: Optional[str] = None
    history_of_present_illness: Optional[str] = None
    blood_pressure: Optional[str] = None
    heart_rate: Optional[int] = None
    diagnosis: Optional[str] = None
    treatment_plan: Optional[str] = None


class Patient(PatientBase, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    uid: str = Field(default_factory=lambda: str(uuid.uuid4()), index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class PatientCreate(PatientBase):
    pass


class PatientRead(PatientBase):
    id: int
    uid: str
    created_at: datetime


class PatientUpdate(SQLModel):
    name: Optional[str] = None
    gender: Optional[str] = None
    dob: Optional[date] = None
    id_number: Optional[str] = None
    phone: Optional[str] = None
    emergency_contact: Optional[str] = None
    blood_type: Optional[str] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    allergies: Optional[str] = None
    medical_history: Optional[str] = None
    chief_complaint: Optional[str] = None
    history_of_present_illness: Optional[str] = None
    blood_pressure: Optional[str] = None
    heart_rate: Optional[int] = None
    diagnosis: Optional[str] = None
    treatment_plan: Optional[str] = None


# ══════════════════════════════════════════════════════════════════════════════
#  医学影像模型
# ══════════════════════════════════════════════════════════════════════════════
class MedicalImage(SQLModel, table=True):
    """存储病人医学影像（X光、CT、MRI等）"""
    id: Optional[int] = Field(default=None, primary_key=True)
    patient_uid: str = Field(index=True, foreign_key="patient.uid")
    image_type: str = Field(default="X光")  # X光/CT/MRI/超声/其他
    file_path: str  # 文件本地路径
    description: Optional[str] = None  # 影像描述
    exam_date: Optional[date] = None  # 检查日期
    doctor_notes: Optional[str] = None  # 医生备注
    created_at: datetime = Field(default_factory=datetime.utcnow)
