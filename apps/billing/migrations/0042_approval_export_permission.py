"""ARCH-11 项三：审批历史导出专项权限点（DOC-100 R-10，2026-12-20）。

裁定要求（R-10，逐条落实，勿放宽）：
  * 5 维检索导出；
  * 10000 行上限；
  * 列白名单，**禁止 ``payload_snapshot``**；
  * 每次导出写审计；
  * 使用 ``ExportCredential.Kind.APPROVAL``，TTL 15 分钟；
  * 权限码纳入 ``SENSITIVE_ACTIONS``。

本迁移只创建权限点本体。审批历史属财务域高危读面，该码**独立于**
``hotelapp.finance_access`` 与 ``core.audit_view``——不得借后两者变相获得。
"""

from django.db import migrations

CODENAME = "approval_export"
NAME = "能导出审批历史（5 维检索，禁 payload 快照）"


def create_approval_export_permission(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    ct, _ = ContentType.objects.get_or_create(app_label="billing", model="approvalrecord")
    Permission.objects.get_or_create(content_type=ct, codename=CODENAME, defaults={"name": NAME})


def remove_approval_export_permission(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    ct = ContentType.objects.filter(app_label="billing", model="approvalrecord").first()
    if ct is None:
        return
    Permission.objects.filter(content_type=ct, codename=CODENAME).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("billing", "0041_legal_hold_permissions"),
        ("core", "0021_export_credential_approval_kind"),
    ]

    operations = [
        migrations.RunPython(create_approval_export_permission, remove_approval_export_permission),
    ]
