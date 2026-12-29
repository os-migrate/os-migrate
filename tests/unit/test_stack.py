from __future__ import absolute_import, division, print_function

__metaclass__ = type

import copy
import unittest
from unittest import mock

import openstack

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    const,
    exc,
    resource_map,
    stack,
    stack_template,
)


def _server_data(name, flavor="m1.small", network="private", security_group="default"):
    return {
        "params": {
            "name": name,
            "flavor_ref": {"name": flavor},
            "ports": [
                {"params": {"network_ref": {"name": network}}},
            ],
            "security_group_refs": [{"name": security_group}],
        },
    }


def _volume(volume_uuid, boot_index, delete_on_termination=True):
    return {
        "boot_index": boot_index,
        "delete_on_termination": delete_on_termination,
        "destination_type": "volume",
        "source_type": "volume",
        "uuid": volume_uuid,
    }


def _assert_volume_uuids_absent(test, resources, volume_uuids):
    rendered = str(resources)
    for volume_uuid in volume_uuids:
        test.assertNotIn(volume_uuid, rendered)


def sdk_stack():
    return openstack.orchestration.v1.stack.Stack(
        id="uuid-stack",
        name="os-migrate-test",
        status="CREATE_COMPLETE",
        status_reason="Stack CREATE completed successfully",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:01:00Z",
        description="test stack",
        is_rollback_disabled=False,
        parameters={"boot_volume_id": "uuid-boot"},
        timeout_mins=60,
    )


class TestStack(unittest.TestCase):

    def test_from_sdk(self):
        res = stack.Stack.from_sdk(None, sdk_stack())
        self.assertEqual(const.RES_TYPE_STACK, res.type())
        self.assertEqual("uuid-stack", res.info()["id"])
        self.assertEqual("os-migrate-test", res.params()["name"])
        self.assertEqual(60, res.params()["timeout_mins"])
        self.assertFalse(res.params()["is_rollback_disabled"])

    def test_resource_map_entry(self):
        self.assertIs(
            stack.Stack, resource_map.RESOURCE_MAP[const.RES_TYPE_STACK]
        )

    def test_build_heat_template_boot_only(self):
        template, parameters = stack_template.StackTemplate.build_heat_template(
            _server_data("vm1"),
            [_volume("uuid-boot", 0)],
            "os-migrate-test",
        )
        resources = template["resources"]
        block_devices = resources["vm1_instance"]["properties"]["block_device_mapping_v2"]

        self.assertEqual("2015-04-30", template["heat_template_version"])
        self.assertIn("os-migrate-test", template["description"])
        self.assertIsInstance(resources, dict)
        self.assertEqual(
            ["vm1_boot_volume", "vm1_port", "vm1_instance"],
            list(resources.keys()),
        )
        self.assertEqual("OS::Cinder::Volume", resources["vm1_boot_volume"]["type"])
        self.assertEqual(
            {"get_param": "vm1_boot_volume_id"},
            resources["vm1_boot_volume"]["external_id"],
        )
        self.assertEqual(1, len(block_devices))
        self.assertEqual(0, block_devices[0]["boot_index"])
        self.assertFalse(block_devices[0]["delete_on_termination"])
        self.assertEqual(
            {"get_resource": "vm1_boot_volume"},
            block_devices[0]["volume_id"],
        )
        self.assertEqual("uuid-boot", parameters["vm1_boot_volume_id"])
        self.assertEqual("default", parameters["security_group_id"])
        _assert_volume_uuids_absent(self, resources, ["uuid-boot"])

    def test_build_heat_template_extra_volumes(self):
        volume_uuids = ["uuid-boot", "uuid-data-0", "uuid-data-1"]
        template, parameters = stack_template.StackTemplate.build_heat_template(
            _server_data("vm1"),
            [
                _volume("uuid-boot", 0),
                _volume("uuid-data-0", -1),
                _volume("uuid-data-1", -1),
            ],
            "os-migrate-test",
        )
        resources = template["resources"]
        block_devices = resources["vm1_instance"]["properties"]["block_device_mapping_v2"]

        self.assertEqual(
            [
                "vm1_boot_volume",
                "vm1_data_volume_0",
                "vm1_data_volume_1",
                "vm1_port",
                "vm1_instance",
            ],
            list(resources.keys()),
        )
        for index, volume_uuid in enumerate(volume_uuids[1:]):
            resource_name = "vm1_data_volume_{0}".format(index)
            param_name = "vm1_data_volume_{0}_id".format(index)
            self.assertEqual("OS::Cinder::Volume", resources[resource_name]["type"])
            self.assertEqual(
                {"get_param": param_name},
                resources[resource_name]["external_id"],
            )
            self.assertEqual(volume_uuid, parameters[param_name])
        self.assertEqual([0, 1, 2], [entry["boot_index"] for entry in block_devices])
        self.assertEqual(
            [
                {"get_resource": "vm1_boot_volume"},
                {"get_resource": "vm1_data_volume_0"},
                {"get_resource": "vm1_data_volume_1"},
            ],
            [entry["volume_id"] for entry in block_devices],
        )
        self.assertTrue(all(entry["delete_on_termination"] is False for entry in block_devices))
        _assert_volume_uuids_absent(self, resources, volume_uuids)

    def test_build_heat_template_sanitizes_name(self):
        template, parameters = stack_template.StackTemplate.build_heat_template(
            _server_data("web-1.example"),
            [_volume("uuid-boot", 0)],
            "os-migrate-test",
        )
        resources = template["resources"]
        instance = resources["web_1_example_instance"]["properties"]

        self.assertEqual(
            ["web_1_example_boot_volume", "web_1_example_port", "web_1_example_instance"],
            list(resources.keys()),
        )
        self.assertIn("web_1_example_boot_volume_id", parameters)
        self.assertEqual("web-1.example", instance["name"])
        self.assertNotIn("-", "".join(resources.keys()))
        self.assertNotIn(".", "".join(resources.keys()))
        _assert_volume_uuids_absent(self, resources, ["uuid-boot"])

    def test_build_heat_template_raises_when_block_device_mapping_is_empty(self):
        with self.assertRaisesRegex(ValueError, "boot volume is missing"):
            stack_template.StackTemplate.build_heat_template(
                _server_data("vm1"),
                [],
                "os-migrate-test",
            )

    def test_build_heat_template_raises_when_boot_index_zero_is_missing(self):
        with self.assertRaisesRegex(ValueError, "boot volume is missing"):
            stack_template.StackTemplate.build_heat_template(
                _server_data("vm1"),
                [_volume("uuid-data-0", -1), _volume("uuid-data-1", 1)],
                "os-migrate-test",
            )

    def test_create_sdk_res_builds_template_for_boot_only_without_mutating_params(self):
        conn = mock.Mock()
        expected_stack = sdk_stack()
        conn.orchestration.create_stack.return_value = expected_stack
        server_data = _server_data("vm1")
        bdm = [_volume("uuid-boot", 0)]
        sdk_params = {
            "name": "os-migrate-vm1",
            "server_data": server_data,
            "block_device_mapping": bdm,
        }
        original_params = copy.deepcopy(sdk_params)

        with mock.patch.object(
            stack_template.StackTemplate,
            "build_heat_template",
            wraps=stack_template.StackTemplate.build_heat_template,
        ) as build_mock:
            result = stack.Stack._create_sdk_res(conn, sdk_params)

        self.assertIs(expected_stack, result)
        build_mock.assert_called_once_with(server_data, bdm, "os-migrate-vm1")
        conn.orchestration.create_stack.assert_called_once()
        call_kwargs = conn.orchestration.create_stack.call_args.kwargs
        self.assertEqual("os-migrate-vm1", call_kwargs["name"])
        self.assertNotIn("server_data", call_kwargs)
        self.assertNotIn("block_device_mapping", call_kwargs)
        self.assertEqual("2015-04-30", call_kwargs["template"]["heat_template_version"])
        self.assertEqual("uuid-boot", call_kwargs["parameters"]["vm1_boot_volume_id"])
        self.assertEqual(original_params, sdk_params)

    def test_create_sdk_res_builds_template_for_multi_volume_without_mutating_params(
        self,
    ):
        conn = mock.Mock()
        expected_stack = sdk_stack()
        conn.orchestration.create_stack.return_value = expected_stack
        server_data = _server_data("vm1")
        bdm = [_volume("uuid-boot", 0), _volume("uuid-data-0", -1)]
        sdk_params = {
            "name": "os-migrate-vm1",
            "server_data": server_data,
            "block_device_mapping": bdm,
        }
        original_params = copy.deepcopy(sdk_params)

        result = stack.Stack._create_sdk_res(conn, sdk_params)

        self.assertIs(expected_stack, result)
        call_kwargs = conn.orchestration.create_stack.call_args.kwargs
        self.assertEqual("uuid-boot", call_kwargs["parameters"]["vm1_boot_volume_id"])
        self.assertEqual(
            "uuid-data-0",
            call_kwargs["parameters"]["vm1_data_volume_0_id"],
        )
        self.assertIn("vm1_data_volume_0", call_kwargs["template"]["resources"])
        self.assertEqual(original_params, sdk_params)

    def test_create_sdk_res_forwards_prebuilt_template_and_parameters(self):
        conn = mock.Mock()
        expected_stack = sdk_stack()
        conn.orchestration.create_stack.return_value = expected_stack
        template = {"heat_template_version": "2015-04-30", "resources": {}}
        parameters = {"vm1_boot_volume_id": "uuid-boot"}
        sdk_params = {
            "name": "os-migrate-vm1",
            "template": template,
            "parameters": parameters,
        }
        original_params = copy.deepcopy(sdk_params)

        with mock.patch.object(
            stack_template.StackTemplate,
            "build_heat_template",
        ) as build_mock:
            result = stack.Stack._create_sdk_res(conn, sdk_params)

        self.assertIs(expected_stack, result)
        build_mock.assert_not_called()
        conn.orchestration.create_stack.assert_called_once_with(
            name="os-migrate-vm1",
            template=template,
            parameters=parameters,
        )
        self.assertEqual(original_params, sdk_params)

    def test_find_sdk_res_returns_matching_stack(self):
        conn = mock.Mock()
        expected_stack = sdk_stack()
        conn.orchestration.find_stack.return_value = expected_stack

        result = stack.Stack._find_sdk_res(conn, "os-migrate-test")

        self.assertIs(expected_stack, result)
        conn.orchestration.find_stack.assert_called_once_with(
            "os-migrate-test",
            ignore_missing=True,
        )

    def test_find_sdk_res_returns_none_when_stack_is_absent(self):
        conn = mock.Mock()
        conn.orchestration.find_stack.return_value = None

        result = stack.Stack._find_sdk_res(conn, "os-migrate-missing")

        self.assertIsNone(result)
        conn.orchestration.find_stack.assert_called_once_with(
            "os-migrate-missing",
            ignore_missing=True,
        )

    def test_find_sdk_res_raises_unexpected_value_for_non_string_name(self):
        conn = mock.Mock()
        for invalid_name in (None, 123):
            with self.assertRaises(exc.UnexpectedValue):
                stack.Stack._find_sdk_res(conn, invalid_name)
        conn.orchestration.find_stack.assert_not_called()

    def test_find_sdk_res_raises_unsupported_for_non_empty_filters(self):
        conn = mock.Mock()
        with self.assertRaises(exc.Unsupported):
            stack.Stack._find_sdk_res(conn, "os-migrate-test", filters={"status": "ok"})
        conn.orchestration.find_stack.assert_not_called()

    def test_find_sdk_res_raises_not_found_exception_on_sdk_error(self):
        conn = mock.Mock()
        conn.orchestration.find_stack.side_effect = openstack.exceptions.HttpException(
            "heat unavailable",
        )
        with self.assertRaisesRegex(exc.NotFoundException, "heat unavailable"):
            stack.Stack._find_sdk_res(conn, "os-migrate-test")
