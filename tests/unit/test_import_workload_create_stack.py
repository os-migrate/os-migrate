from __future__ import absolute_import, division, print_function

__metaclass__ = type

from pathlib import Path
import tempfile
import unittest
from unittest import mock

import openstack
import yaml

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    const,
    stack_template,
)
from ansible_collections.os_migrate.os_migrate.plugins.modules import (
    import_workload_create_stack as create_stack_mod,
)


def _workload_data(name="vm1", flavor="m1.small", network="private", sg="default"):
    return {
        "params": {
            "name": name,
            "flavor_ref": {"name": flavor},
            "ports": [{"params": {"network_ref": {"name": network}}}],
            "security_group_refs": [{"name": sg}],
        }
    }


def _volume(volume_uuid, boot_index):
    return {
        "boot_index": boot_index,
        "delete_on_termination": True,
        "destination_type": "volume",
        "source_type": "volume",
        "uuid": volume_uuid,
    }


def _sdk_stack(
    stack_id="uuid-stack-1", name="os-migrate-vm1", status="CREATE_COMPLETE",
    status_reason="Stack CREATE completed successfully",
):
    return openstack.orchestration.v1.stack.Stack(
        id=stack_id, name=name, status=status, status_reason=status_reason,
        created_at="2026-01-01T00:00:00Z", updated_at="2026-01-01T00:01:00Z",
        description="Migrated workloads managed by os-migrate",
        is_rollback_disabled=False, parameters={"vm1_boot_volume_id": "uuid-boot"},
        timeout_mins=30,
    )


class TestImportWorkloadCreateStack(unittest.TestCase):

    def test_creates_stack_in_expected_api_call_order_with_polling(self):
        call_order = []
        in_progress = _sdk_stack(status="CREATE_IN_PROGRESS", status_reason="Working")
        completed = _sdk_stack(status="CREATE_COMPLETE")
        get_responses = iter([in_progress, completed])

        conn = mock.Mock()
        conn.orchestration.find_stack.side_effect = (
            lambda *a, **kw: call_order.append("find_stack") or None
        )
        conn.orchestration.validate_template.side_effect = (
            lambda **kw: call_order.append("validate_template") or {}
        )
        conn.orchestration.create_stack.side_effect = (
            lambda **kw: call_order.append("create_stack") or in_progress
        )
        conn.orchestration.get_stack.side_effect = (
            lambda ref: call_order.append("get_stack") or next(get_responses)
        )

        now, sleeps = [0.0], []

        def fake_sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds

        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_path = Path(tmpdir) / "heat_templates" / "vm1.yaml"
            result = create_stack_mod.create_workload_stack(
                conn, _workload_data("vm1"), [_volume("uuid-boot", 0)],
                "os-migrate-vm1", str(tpl_path),
                timeout=1800, poll_interval=5, clock=lambda: now[0], sleep=fake_sleep,
            )

        expected_order = [
            "find_stack", "validate_template", "create_stack", "get_stack", "get_stack",
        ]
        self.assertEqual(expected_order, call_order)
        self.assertEqual([5], sleeps)
        self.assertTrue(result["changed"])
        self.assertEqual("uuid-stack-1", result["stack_id"])
        self.assertEqual("os-migrate-vm1", result["stack_name"])

    def test_writes_per_vm_yaml_creating_parent_dirs_and_round_trips_identically(self):
        conn = mock.Mock()
        completed = _sdk_stack()
        conn.orchestration.find_stack.return_value = None
        conn.orchestration.create_stack.return_value = completed
        conn.orchestration.get_stack.return_value = completed

        data, bdm = _workload_data("vm1"), [_volume("uuid-boot", 0)]
        build = stack_template.StackTemplate.build_heat_template
        expected_tpl, expected_params = build(data, bdm, "os-migrate-vm1")

        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_path = Path(tmpdir) / "nested" / "heat_templates" / "vm1.yaml"
            result = create_stack_mod.create_workload_stack(
                conn, data, bdm, "os-migrate-vm1", str(tpl_path),
            )
            self.assertTrue(tpl_path.is_file())
            with tpl_path.open("r", encoding="utf-8") as handle:
                loaded_tpl = yaml.safe_load(handle)

        self.assertEqual(expected_tpl, loaded_tpl)
        self.assertEqual(str(tpl_path), result["template_path"])
        conn.orchestration.validate_template.assert_called_once_with(
            template=expected_tpl,
        )
        conn.orchestration.create_stack.assert_called_once_with(
            name="os-migrate-vm1", template=expected_tpl, parameters=expected_params,
        )

    def test_creates_stack_for_boot_only_and_multi_volume_mappings(self):
        multi_bdm = [
            _volume("uuid-boot", 0),
            _volume("uuid-data-0", -1),
            _volume("uuid-data-1", -1),
        ]
        cases = [
            ("boot-only", [_volume("uuid-boot", 0)], ["vm1_boot_volume_id"]),
            (
                "multi-volume",
                multi_bdm,
                ["vm1_boot_volume_id", "vm1_data_volume_0_id", "vm1_data_volume_1_id"],
            ),
        ]
        for label, bdm, expected_keys in cases:
            with self.subTest(case=label):
                conn = mock.Mock()
                completed = _sdk_stack(name="os-migrate-vm1")
                conn.orchestration.find_stack.return_value = None
                conn.orchestration.create_stack.return_value = completed
                conn.orchestration.get_stack.return_value = completed

                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / f"{label}.yaml"
                    result = create_stack_mod.create_workload_stack(
                        conn, _workload_data("vm1"), bdm,
                        "os-migrate-vm1", str(tpl_path),
                    )

                self.assertTrue(result["changed"])
                self.assertEqual("uuid-stack-1", result["stack_id"])
                self.assertEqual("os-migrate-vm1", result["stack_name"])
                self.assertEqual(const.RES_TYPE_STACK, result["stack"]["type"])
                self.assertEqual("uuid-stack-1", result["stack"]["_info"]["id"])
                self.assertEqual("CREATE_COMPLETE", result["stack"]["_info"]["status"])
                self.assertEqual(str(tpl_path), result["template_path"])
                sent = conn.orchestration.create_stack.call_args.kwargs["parameters"]
                for key in expected_keys:
                    self.assertIn(key, sent)

    def test_returns_unchanged_when_existing_stack_is_create_complete(self):
        conn = mock.Mock()
        existing = _sdk_stack(status="CREATE_COMPLETE")
        conn.orchestration.find_stack.return_value = existing

        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_path = Path(tmpdir) / "heat_templates" / "vm1.yaml"
            result = create_stack_mod.create_workload_stack(
                conn, _workload_data("vm1"), [_volume("uuid-boot", 0)],
                "os-migrate-vm1", str(tpl_path),
            )
            self.assertFalse(tpl_path.exists())

        self.assertFalse(result["changed"])
        self.assertEqual("uuid-stack-1", result["stack_id"])
        self.assertEqual("os-migrate-vm1", result["stack_name"])
        self.assertEqual(const.RES_TYPE_STACK, result["stack"]["type"])
        self.assertEqual(str(tpl_path), result["template_path"])
        conn.orchestration.validate_template.assert_not_called()
        conn.orchestration.create_stack.assert_not_called()
        conn.orchestration.get_stack.assert_not_called()
