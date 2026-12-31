from __future__ import absolute_import, division, print_function

__metaclass__ = type

from pathlib import Path
import tempfile
import unittest
from unittest import mock

import openstack

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    exc,
    stack,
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
    stack_id="uuid-stack-1",
    name="os-migrate-vm1",
    status="CREATE_FAILED",
    status_reason="Resource CREATE failed: quota exceeded",
):
    return openstack.orchestration.v1.stack.Stack(
        id=stack_id,
        name=name,
        status=status,
        status_reason=status_reason,
    )


class TestImportWorkloadCreateStackErrors(unittest.TestCase):

    def _assert_no_heat_calls(self, conn):
        conn.orchestration.find_stack.assert_not_called()
        conn.orchestration.validate_template.assert_not_called()
        conn.orchestration.create_stack.assert_not_called()
        conn.orchestration.get_stack.assert_not_called()

    def test_fails_fast_when_boot_volume_is_missing_or_data_copy_disabled(self):
        cases = [
            ("empty-data-copy-false", []),
            ("no-boot-index-zero", [_volume("uuid-data-0", -1), _volume("uuid-1", 1)]),
        ]
        for label, bdm in cases:
            with self.subTest(case=label):
                conn = mock.Mock()
                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / "heat_templates" / "vm1.yaml"
                    with self.assertRaisesRegex(ValueError, "boot volume is missing"):
                        create_stack_mod.create_workload_stack(
                            conn,
                            _workload_data("vm1"),
                            bdm,
                            "os-migrate-vm1",
                            str(tpl_path),
                        )
                    self.assertFalse(tpl_path.exists())
                self._assert_no_heat_calls(conn)

    def test_fails_fast_on_incomplete_or_malformed_workload_data(self):
        cases = [
            ("non-dict", "not-a-dict", "expected a dict"),
            ("missing-params", {}, "params"),
            (
                "missing-name",
                {"params": {**_workload_data()["params"], "name": ""}},
                "params.name",
            ),
            (
                "missing-flavor",
                {"params": {**_workload_data()["params"], "flavor_ref": {}}},
                "params.flavor_ref.name",
            ),
            (
                "empty-ports",
                {"params": {**_workload_data()["params"], "ports": []}},
                "params.ports",
            ),
            (
                "missing-network-ref",
                {"params": {**_workload_data()["params"], "ports": [{"params": {}}]}},
                "network_ref.name",
            ),
            (
                "empty-security-groups",
                {"params": {**_workload_data()["params"], "security_group_refs": []}},
                "security_group_refs",
            ),
        ]
        for label, bad_data, expected_msg in cases:
            with self.subTest(case=label):
                conn = mock.Mock()
                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / "vm1.yaml"
                    with self.assertRaisesRegex(ValueError, expected_msg):
                        create_stack_mod.create_workload_stack(
                            conn,
                            bad_data,
                            [_volume("uuid-boot", 0)],
                            "os-migrate-vm1",
                            str(tpl_path),
                        )
                    self.assertFalse(tpl_path.exists())
                self._assert_no_heat_calls(conn)

    def test_collects_multiple_workload_data_errors_in_one_failure(self):
        conn = mock.Mock()
        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_path = Path(tmpdir) / "vm1.yaml"
            with self.assertRaises(ValueError) as ctx:
                create_stack_mod.create_workload_stack(
                    conn,
                    {"params": {}},
                    [_volume("uuid-boot", 0)],
                    "os-migrate-vm1",
                    str(tpl_path),
                )
        msg = str(ctx.exception)
        self.assertIn("params.name", msg)
        self.assertIn("params.flavor_ref.name", msg)
        self.assertIn("params.ports", msg)
        self.assertIn("params.security_group_refs", msg)
        self._assert_no_heat_calls(conn)

    def test_fails_fast_on_invalid_heat_stack_names(self):
        for bad_name in ("", "1-vm", "os migrate", "vm$1", "-leading-dash", 123):
            with self.subTest(stack_name=bad_name):
                conn = mock.Mock()
                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / "vm1.yaml"
                    with self.assertRaisesRegex(ValueError, "Invalid Heat stack name"):
                        create_stack_mod.create_workload_stack(
                            conn,
                            _workload_data("vm1"),
                            [_volume("uuid-boot", 0)],
                            bad_name,
                            str(tpl_path),
                        )
                    self.assertFalse(tpl_path.exists())
                self._assert_no_heat_calls(conn)

    def test_fails_cleanly_on_template_mkdir_or_write_os_error(self):
        cases = [
            ("mkdir-permission-denied", "mkdir", PermissionError("mkdir denied")),
            ("open-read-only-fs", "open", OSError("read-only filesystem")),
        ]
        for label, target_attr, error in cases:
            with self.subTest(case=label):
                conn = mock.Mock()
                conn.orchestration.find_stack.return_value = None
                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = str(Path(tmpdir) / "heat_templates" / "vm1.yaml")
                    with mock.patch.object(Path, target_attr, side_effect=error):
                        with self.assertRaises(OSError) as ctx:
                            create_stack_mod.create_workload_stack(
                                conn,
                                _workload_data("vm1"),
                                [_volume("uuid-boot", 0)],
                                "os-migrate-vm1",
                                tpl_path,
                            )
                self.assertIn(tpl_path, str(ctx.exception))
                self.assertIn(str(error), str(ctx.exception))
                conn.orchestration.validate_template.assert_not_called()
                conn.orchestration.create_stack.assert_not_called()
                conn.orchestration.get_stack.assert_not_called()

    def test_fails_immediately_when_validate_template_raises_sdk_error(self):
        sdk_errors = [
            openstack.exceptions.BadRequestException("invalid HOT property"),
            openstack.exceptions.HttpException("heat validation error"),
        ]
        for sdk_err in sdk_errors:
            with self.subTest(error=type(sdk_err).__name__):
                conn = mock.Mock()
                conn.orchestration.find_stack.return_value = None
                conn.orchestration.validate_template.side_effect = sdk_err

                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / "vm1.yaml"
                    with self.assertRaises(openstack.exceptions.SDKException):
                        create_stack_mod.create_workload_stack(
                            conn,
                            _workload_data("vm1"),
                            [_volume("uuid-boot", 0)],
                            "os-migrate-vm1",
                            str(tpl_path),
                        )
                conn.orchestration.create_stack.assert_not_called()
                conn.orchestration.get_stack.assert_not_called()

    def test_propagates_find_sdk_res_errors_without_calling_create_stack(self):
        find_errors = [
            exc.UnexpectedValue("name_or_id", "str", int),
            exc.Unsupported("filters are not supported"),
            exc.NotFoundException("Failed to find stack: heat timeout"),
        ]
        for find_err in find_errors:
            with self.subTest(error=type(find_err).__name__):
                conn = mock.Mock()
                with mock.patch.object(
                    stack.Stack, "_find_sdk_res", side_effect=find_err
                ):
                    with tempfile.TemporaryDirectory() as tmpdir:
                        tpl_path = Path(tmpdir) / "vm1.yaml"
                        with self.assertRaises(type(find_err)):
                            create_stack_mod.create_workload_stack(
                                conn,
                                _workload_data("vm1"),
                                [_volume("uuid-boot", 0)],
                                "os-migrate-vm1",
                                str(tpl_path),
                            )
                        self.assertFalse(tpl_path.exists())
                conn.orchestration.validate_template.assert_not_called()
                conn.orchestration.create_stack.assert_not_called()

    def test_fails_deterministically_for_non_complete_preexisting_stack(self):
        statuses = [
            ("CREATE_FAILED", "Nova quota exceeded"),
            ("ROLLBACK_COMPLETE", "Rolled back after port error"),
            ("CREATE_IN_PROGRESS", "Stack creation already running"),
        ]
        for status, reason in statuses:
            with self.subTest(status=status):
                conn = mock.Mock()
                conn.orchestration.find_stack.return_value = _sdk_stack(
                    status=status, status_reason=reason
                )
                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / "vm1.yaml"
                    with self.assertRaises(exc.CannotConverge) as ctx:
                        create_stack_mod.create_workload_stack(
                            conn,
                            _workload_data("vm1"),
                            [_volume("uuid-boot", 0)],
                            "os-migrate-vm1",
                            str(tpl_path),
                        )
                    self.assertFalse(tpl_path.exists())
                msg = str(ctx.exception)
                self.assertIn("os-migrate-vm1", msg)
                self.assertIn(status, msg)
                self.assertIn(reason, msg)
                conn.orchestration.validate_template.assert_not_called()
                conn.orchestration.create_stack.assert_not_called()

    def test_fails_cleanly_when_create_stack_raises_sdk_error(self):
        sdk_errors = [
            openstack.exceptions.HttpException("quota exceeded"),
            openstack.exceptions.ConflictException("stack already exists"),
            openstack.exceptions.ForbiddenException("auth denied"),
        ]
        for sdk_err in sdk_errors:
            with self.subTest(error=type(sdk_err).__name__):
                conn = mock.Mock()
                conn.orchestration.find_stack.return_value = None
                conn.orchestration.create_stack.side_effect = sdk_err
                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / "vm1.yaml"
                    with self.assertRaises(openstack.exceptions.SDKException):
                        create_stack_mod.create_workload_stack(
                            conn,
                            _workload_data("vm1"),
                            [_volume("uuid-boot", 0)],
                            "os-migrate-vm1",
                            str(tpl_path),
                        )
                conn.orchestration.get_stack.assert_not_called()

    def test_fails_immediately_when_polling_returns_terminal_failure_status(self):
        terminal_statuses = [
            ("CREATE_FAILED", "Server failed to boot"),
            ("ROLLBACK_COMPLETE", "Rollback succeeded after failure"),
            ("ROLLBACK_FAILED", "Rollback could not delete port"),
            ("DELETE_COMPLETE", "Stack was deleted during creation"),
        ]
        for status, reason in terminal_statuses:
            with self.subTest(status=status):
                conn = mock.Mock()
                conn.orchestration.find_stack.return_value = None
                conn.orchestration.create_stack.return_value = _sdk_stack(
                    status="CREATE_IN_PROGRESS", status_reason="Started"
                )
                conn.orchestration.get_stack.return_value = _sdk_stack(
                    status=status, status_reason=reason
                )
                sleep_mock = mock.Mock()
                with tempfile.TemporaryDirectory() as tmpdir:
                    tpl_path = Path(tmpdir) / "vm1.yaml"
                    with self.assertRaises(exc.CannotConverge) as ctx:
                        create_stack_mod.create_workload_stack(
                            conn,
                            _workload_data("vm1"),
                            [_volume("uuid-boot", 0)],
                            "os-migrate-vm1",
                            str(tpl_path),
                            timeout=60,
                            clock=lambda: 0.0,
                            sleep=sleep_mock,
                        )
                msg = str(ctx.exception)
                self.assertIn(status, msg)
                self.assertIn(reason, msg)
                sleep_mock.assert_not_called()

    def test_fails_with_timeout_and_last_observed_status_using_fake_clock(self):
        conn = mock.Mock()
        in_progress = _sdk_stack(status="CREATE_IN_PROGRESS", status_reason="Working")
        conn.orchestration.find_stack.return_value = None
        conn.orchestration.create_stack.return_value = in_progress
        conn.orchestration.get_stack.return_value = in_progress

        now, sleeps = [100.0], []

        def fake_sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds

        with tempfile.TemporaryDirectory() as tmpdir:
            tpl_path = Path(tmpdir) / "vm1.yaml"
            with self.assertRaises(exc.CannotConverge) as ctx:
                create_stack_mod.create_workload_stack(
                    conn,
                    _workload_data("vm1"),
                    [_volume("uuid-boot", 0)],
                    "os-migrate-vm1",
                    str(tpl_path),
                    timeout=12,
                    poll_interval=5,
                    clock=lambda: now[0],
                    sleep=fake_sleep,
                )

        msg = str(ctx.exception)
        self.assertIn("12s", msg)
        self.assertIn("os-migrate-vm1", msg)
        self.assertIn("CREATE_IN_PROGRESS", msg)
        self.assertEqual([5, 5, 2.0], sleeps)

    def test_run_module_translates_expected_errors_to_fail_json(self):
        errors = [
            ValueError("boot volume is missing"),
            OSError("Failed to write Heat template"),
            exc.CannotConverge("Stack failed"),
            exc.NotFoundException("Failed to find stack"),
            openstack.exceptions.BadRequestException("invalid HOT template"),
        ]
        for err in errors:
            with self.subTest(error=type(err).__name__):
                fake_module = mock.Mock()
                fake_module.params = {
                    "data": _workload_data("vm1"),
                    "block_device_mapping": [_volume("uuid-boot", 0)],
                    "stack_name": "os-migrate-vm1",
                    "template_path": "/tmp/vm1.yaml",
                    "timeout": 1800,
                }
                with mock.patch.object(
                    create_stack_mod, "AnsibleModule", return_value=fake_module
                ), mock.patch.object(
                    create_stack_mod.os_auth, "get_connection", return_value=mock.Mock()
                ), mock.patch.object(
                    create_stack_mod, "create_workload_stack", side_effect=err
                ):
                    create_stack_mod.run_module()

                fake_module.fail_json.assert_called_once_with(msg=str(err))
                fake_module.exit_json.assert_not_called()
