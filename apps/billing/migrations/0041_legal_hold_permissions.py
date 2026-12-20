"""B-04 G-1：法律冻结申请/解除两项专项权限点（DOC-100 R-04，2026-12-20）。

背景：``LegalHold`` 的申请函数 ``request_legal_hold()`` 此前全仓无任何
调用方、也无对应端点——Legal Hold 实际上不可用（B-04 G-1 所述）。
接通它需要两个可授予的权限点，且必须与既有 ``guests.retention_*`` 三项
同构（申请权与审批权分离，审批复用 ``guests.retention_approve``）。

只创建权限点本体；角色授权由身份域承接，不在本迁移写死。

边界（与 R-04 一致，勿放宽）：
  * 不携带任何数据删除能力——冻结只增加限制，解除也只撤销限制；
  * 冻结生效必须在审批通过后（``confirm_legal_hold``），申请权本身
    不构成生效权；
  * 生产匿名化/物理删除仍为冻结状态，本迁移不触碰。
"""

from django.db import migrations

PERMISSIONS = (
    ("legal_hold", "能申请法律冻结（须经审批，申请人≠审批人）"),
    ("legal_hold_release", "能解除法律冻结（须填解除原因并留审计）"),
)


def create_legal_hold_permissions(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    ct, _ = ContentType.objects.get_or_create(app_label="privacy", model="legalhold")
    for codename, name in PERMISSIONS:
        Permission.objects.get_or_create(
            content_type=ct, codename=codename, defaults={"name": name}
        )


def remove_legal_hold_permissions(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    ContentType = apps.get_model("contenttypes", "ContentType")
    ct = ContentType.objects.filter(app_label="privacy", model="legalhold").first()
    if ct is None:
        return
    Permission.objects.filter(
        content_type=ct, codename__in=[codename for codename, _ in PERMISSIONS]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("billing", "0040_approval_event")]

    operations = [
        migrations.RunPython(create_legal_hold_permissions, remove_legal_hold_permissions),
    ]
