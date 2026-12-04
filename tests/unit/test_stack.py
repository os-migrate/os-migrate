from __future__ import absolute_import, division, print_function

__metaclass__ = type

import openstack
import unittest

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    const,
    stack_template,
    resource_map,
    stack,
)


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

    @unittest.skip("TODO: implement the create-mode template builder")
    def test_build_heat_template_create_mode(self):
        template, parameters = stack_template.StackTemplate().build_heat_template(
            [
                {
                    "name": "vm1",
                    "boot_volume_id": "uuid-boot",
                    "data_volume_ids": ["uuid-data"],
                    "flavor": "uuid-flavor",
                    "network": "uuid-net",
                    "security_groups": ["uuid-sg"],
                }
            ],
            "os-migrate-test",
        )
        self.assertEqual("2015-04-30", template["heat_template_version"])
        self.assertIn("vm1_instance", template["resources"])
        self.assertIn("vm1_port", template["resources"])
        self.assertEqual("uuid-boot", parameters["vm1_boot_volume_id"])
