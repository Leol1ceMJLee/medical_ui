"""
backup.py - 病人数据备份和云端同步模块
"""
import json
import os
from datetime import datetime, date
from pathlib import Path
from typing import List, Dict, Any
from sqlmodel import Session, select
from models import Patient, MedicalImage
from logger import save_log
import shutil

# 备份目录
BACKUP_DIR = Path("backups")
BACKUP_DIR.mkdir(exist_ok=True)


def _serialize_date(obj):
    """JSON序列化助手：处理日期和datetime对象"""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")


def export_patient_data(session: Session, patient_uid: str = None) -> Dict[str, Any]:
    """
    导出病人数据为字典格式
    
    Args:
        session: 数据库会话
        patient_uid: 病人UID，若为None则导出所有病人
    
    Returns:
        包含病人数据的字典
    """
    if patient_uid:
        # 导出单个病人
        patient = session.exec(select(Patient).where(Patient.uid == patient_uid)).first()
        if not patient:
            return None
        patients = [patient]
    else:
        # 导出所有病人
        patients = session.exec(select(Patient)).all()
    
    export_data = {
        "export_time": datetime.now().isoformat(),
        "version": "1.0",
        "total_patients": len(patients),
        "patients": []
    }
    
    for patient in patients:
        # 获取病人基本信息
        patient_dict = {
            "uid": patient.uid,
            "name": patient.name,
            "gender": patient.gender,
            "dob": patient.dob.isoformat() if patient.dob else None,
            "id_number": patient.id_number,
            "phone": patient.phone,
            "emergency_contact": patient.emergency_contact,
            "blood_type": patient.blood_type,
            "height_cm": patient.height_cm,
            "weight_kg": patient.weight_kg,
            "allergies": patient.allergies,
            "medical_history": patient.medical_history,
            "chief_complaint": patient.chief_complaint,
            "history_of_present_illness": patient.history_of_present_illness,
            "blood_pressure": patient.blood_pressure,
            "heart_rate": patient.heart_rate,
            "diagnosis": patient.diagnosis,
            "treatment_plan": patient.treatment_plan,
            "created_at": patient.created_at.isoformat() if patient.created_at else None,
        }
        
        # 获取关联的医学影像信息
        images = session.exec(
            select(MedicalImage).where(MedicalImage.patient_uid == patient.uid)
        ).all()
        
        patient_dict["images"] = []
        for img in images:
            img_dict = {
                "image_type": img.image_type,
                "file_path": img.file_path,
                "description": img.description,
                "exam_date": img.exam_date.isoformat() if img.exam_date else None,
                "doctor_notes": img.doctor_notes,
                "created_at": img.created_at.isoformat() if img.created_at else None,
            }
            patient_dict["images"].append(img_dict)
        
        export_data["patients"].append(patient_dict)
    
    return export_data


def save_backup_to_file(data: Dict[str, Any], filename: str = None) -> str:
    """
    保存备份数据到本地文件
    
    Args:
        data: 导出的数据字典
        filename: 文件名，若为None则自动生成
    
    Returns:
        保存的文件路径
    """
    if filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"backup_{timestamp}.json"
    
    filepath = BACKUP_DIR / filename
    
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    save_log("BACKUP_CREATED", None, {"file": str(filepath), "patients": data.get("total_patients", 0)})
    return str(filepath)


def load_backup_from_file(filepath: str) -> Dict[str, Any]:
    """
    从文件加载备份数据
    
    Args:
        filepath: 备份文件路径
    
    Returns:
        备份数据字典
    """
    with open(filepath, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    return data


def import_patient_data(session: Session, data: Dict[str, Any], overwrite: bool = False) -> tuple[int, int]:
    """
    从备份数据导入病人信息
    
    Args:
        session: 数据库会话
        data: 备份数据字典
        overwrite: 是否覆盖已存在的病人数据
    
    Returns:
        (导入成功数, 跳过数)
    """
    imported = 0
    skipped = 0
    
    for patient_data in data.get("patients", []):
        uid = patient_data.get("uid")
        
        # 检查是否已存在
        existing = session.exec(select(Patient).where(Patient.uid == uid)).first()
        
        if existing and not overwrite:
            skipped += 1
            continue
        
        if existing and overwrite:
            # 删除旧数据
            session.delete(existing)
        
        # 创建病人记录
        patient = Patient(
            uid=uid,
            name=patient_data.get("name"),
            gender=patient_data.get("gender"),
            dob=datetime.fromisoformat(patient_data["dob"]).date() if patient_data.get("dob") else None,
            id_number=patient_data.get("id_number"),
            phone=patient_data.get("phone"),
            emergency_contact=patient_data.get("emergency_contact"),
            blood_type=patient_data.get("blood_type"),
            height_cm=patient_data.get("height_cm"),
            weight_kg=patient_data.get("weight_kg"),
            allergies=patient_data.get("allergies"),
            medical_history=patient_data.get("medical_history"),
            chief_complaint=patient_data.get("chief_complaint"),
            history_of_present_illness=patient_data.get("history_of_present_illness"),
            blood_pressure=patient_data.get("blood_pressure"),
            heart_rate=patient_data.get("heart_rate"),
            diagnosis=patient_data.get("diagnosis"),
            treatment_plan=patient_data.get("treatment_plan"),
            created_at=datetime.fromisoformat(patient_data["created_at"]) if patient_data.get("created_at") else datetime.utcnow(),
        )
        
        session.add(patient)
        
        # TODO: 导入医学影像信息（需要处理文件复制）
        # 暂时跳过影像导入，因为需要处理文件路径和复制
        
        imported += 1
    
    session.commit()
    save_log("BACKUP_IMPORTED", None, {"imported": imported, "skipped": skipped})
    
    return imported, skipped


# ══════════════════════════════════════════════════════════════════════════════
#  云端同步接口（TODO）
# ══════════════════════════════════════════════════════════════════════════════

class CloudSyncAPI:
    """云端同步API接口（待实现）"""
    
    def __init__(self, api_url: str = None, api_key: str = None):
        """
        初始化云端同步API
        
        Args:
            api_url: API服务器地址
            api_key: API密钥
        """
        self.api_url = api_url or "https://api.example.com"  # TODO: 配置实际API地址
        self.api_key = api_key
        self.enabled = False  # TODO: 当API可用时设为True
    
    def upload_backup(self, data: Dict[str, Any]) -> bool:
        """
        上传备份数据到云端
        
        Args:
            data: 备份数据字典
        
        Returns:
            是否上传成功
        """
        if not self.enabled:
            save_log("CLOUD_SYNC_SKIPPED", None, {"reason": "API not configured"})
            return False
        
        # TODO: 实现实际的API调用
        # 示例代码：
        # import requests
        # response = requests.post(
        #     f"{self.api_url}/backup/upload",
        #     headers={"Authorization": f"Bearer {self.api_key}"},
        #     json=data
        # )
        # return response.status_code == 200
        
        save_log("CLOUD_SYNC_TODO", None, {"message": "Cloud sync not implemented yet"})
        return False
    
    def download_backup(self, backup_id: str = None) -> Dict[str, Any]:
        """
        从云端下载备份数据
        
        Args:
            backup_id: 备份ID，若为None则下载最新备份
        
        Returns:
            备份数据字典
        """
        if not self.enabled:
            save_log("CLOUD_SYNC_SKIPPED", None, {"reason": "API not configured"})
            return None
        
        # TODO: 实现实际的API调用
        # 示例代码：
        # import requests
        # url = f"{self.api_url}/backup/download"
        # if backup_id:
        #     url += f"/{backup_id}"
        # response = requests.get(
        #     url,
        #     headers={"Authorization": f"Bearer {self.api_key}"}
        # )
        # if response.status_code == 200:
        #     return response.json()
        
        save_log("CLOUD_SYNC_TODO", None, {"message": "Cloud sync not implemented yet"})
        return None
    
    def list_backups(self) -> List[Dict[str, Any]]:
        """
        列出云端所有备份
        
        Returns:
            备份列表
        """
        if not self.enabled:
            return []
        
        # TODO: 实现实际的API调用
        save_log("CLOUD_SYNC_TODO", None, {"message": "Cloud sync not implemented yet"})
        return []
