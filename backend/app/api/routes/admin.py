# Admin endpoints. No auth here; in production these sit behind admin authentication.
from fastapi import APIRouter

from app.api.deps import ConnDep, SettingsDep
from app.schemas.coupon import Coupon, CouponProgress
from app.schemas.error import error_responses
from app.schemas.report import Report
from app.services import admin

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/coupons/generate", status_code=201, responses=error_responses(409))
def generate_coupon(conn: ConnDep, settings: SettingsDep) -> Coupon:
    return admin.generate_coupon(conn, settings)


@router.get("/coupons/progress")
def coupon_progress(conn: ConnDep, settings: SettingsDep) -> CouponProgress:
    return admin.coupon_progress(conn, settings)


@router.get("/coupons")
def list_coupons(conn: ConnDep) -> list[Coupon]:
    return admin.list_coupons(conn)


@router.get("/report")
def sales_report(conn: ConnDep) -> Report:
    return admin.sales_report(conn)
