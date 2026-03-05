from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks
from sqlmodel import select
from db import init_db, get_session
from models import Patient, PatientCreate, PatientRead, PatientUpdate
from logger import save_log
from uploader import upload_logs_now

app = FastAPI(title="病历系统")

init_db()


@app.post("/patients", response_model=PatientRead)
def create_patient(patient: PatientCreate, background_tasks: BackgroundTasks, session=Depends(get_session)):
    db_patient = Patient.from_orm(patient)
    session.add(db_patient)
    session.commit()
    session.refresh(db_patient)
    # log creation (store full payload)
    save_log("create", db_patient.uid, payload=db_patient.dict())
    # optionally upload logs asynchronously
    background_tasks.add_task(upload_logs_now)
    return db_patient


@app.get("/patients", response_model=list[PatientRead])
def list_patients(session=Depends(get_session)):
    patients = session.exec(select(Patient)).all()
    return patients


@app.get("/patients/{uid}", response_model=PatientRead)
def get_patient(uid: str, session=Depends(get_session)):
    patient = session.exec(select(Patient).where(Patient.uid == uid)).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    # log read
    save_log("read", uid, payload={"uid": uid})
    return patient


@app.put("/patients/{uid}", response_model=PatientRead)
def update_patient(uid: str, upd: PatientUpdate, background_tasks: BackgroundTasks, session=Depends(get_session)):
    patient = session.exec(select(Patient).where(Patient.uid == uid)).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    patient_data = upd.dict(exclude_unset=True)
    for k, v in patient_data.items():
        setattr(patient, k, v)
    session.add(patient)
    session.commit()
    session.refresh(patient)
    # log update with changed fields
    save_log("update", uid, payload=patient_data)
    background_tasks.add_task(upload_logs_now)
    return patient


@app.delete("/patients/{uid}", status_code=204)
def delete_patient(uid: str, background_tasks: BackgroundTasks, session=Depends(get_session)):
    patient = session.exec(select(Patient).where(Patient.uid == uid)).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    session.delete(patient)
    session.commit()
    # log delete
    save_log("delete", uid, payload={"uid": uid})
    background_tasks.add_task(upload_logs_now)
    return
