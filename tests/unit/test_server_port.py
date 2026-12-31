from __future__ import absolute_import, division, print_function

__metaclass__ = type

import openstack
import unittest


from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    exc,
    server_port,
)


def sdk_server_port(**kwargs):
    sdk_params = {
        "allowed_address_pairs": [],
        "binding_host_id": None,
        "binding_profile": None,
        "binding_vif_details": None,
        "binding_vif_type": None,
        "binding_vnic_type": "normal",
        "created_at": "2020-02-24T17:01:49Z",
        "data_plane_status": None,
        "description": "",
        "device_id": "uuid-test-server",
        "device_owner": "compute:avail_zone",
        "dns_assignment": None,
        "dns_domain": None,
        "dns_name": None,
        "extra_dhcp_opts": [],
        "fixed_ips": [
            {
                "subnet_id": "uuid-test-subnet",
                "ip_address": "192.168.0.11",
            },
        ],
        "is_admin_state_up": True,
        "is_port_security_enabled": True,
        "mac_address": "fa:16:3e:ab:cd:ef",
        "name": "",
        "network_id": "uuid-test-net",
        "project_id": "uuid-test-project",
        "propagate_uplink_status": None,
        "qos_network_policy_id": None,
        "qos_policy_id": None,
        "resource_request": None,
        "revision_number": 6,
        "security_group_ids": ["uuid-test-security-group"],
        "status": "ACTIVE",
        "trunk_details": None,
        "updated_at": "2020-02-24T17:02:05Z",
        "id": "uuid-test-server-port",
        "tags": [],
    }
    if kwargs.get("too_many_ips"):
        sdk_params["fixed_ips"].append(
            {
                "subnet_id": "uuid-test-subnet",
                "ip_address": "192.168.0.12",
            }
        )
    if kwargs.get("allowed_address_pairs"):
        # deliberately unsorted, and with a MAC-less pair
        sdk_params["allowed_address_pairs"] = [
            {"ip_address": "192.168.0.201", "mac_address": "fa:16:3e:ab:cd:ef"},
            {"ip_address": "192.168.0.200", "mac_address": None},
            {"ip_address": "192.168.0.200", "mac_address": "fa:16:3e:ab:cd:ef"},
        ]
    if kwargs.get("port_security_disabled"):
        # A port on a network with port security disabled carries no
        # security groups at all.
        sdk_params["is_port_security_enabled"] = False
        sdk_params["security_group_ids"] = []
    return openstack.network.v2.port.Port(**sdk_params)


def server_port_refs(**kwargs):
    refs = {
        "fixed_ips": [
            {
                "subnet_id": "uuid-test-subnet",
                "ip_address": "192.168.0.11",
            },
        ],
        "fixed_ips_refs": [
            {
                "subnet_ref": {
                    "name": "test-subnet",
                    "project_name": "test-project",
                    "domain_name": "Default",
                },
                "ip_address": "192.168.0.11",
            },
        ],
        "network_id": "uuid-test-net",
        "network_ref": {
            "name": "test-net",
            "project_name": "test-project",
            "domain_name": "Default",
        },
        "security_group_ids": ["uuid-test-security-group"],
        "security_group_refs": [
            {
                "name": "test-security-group",
                "project_name": "test-project",
                "domain_name": "Default",
            },
        ],
    }
    if kwargs.get("no_security_groups"):
        refs["security_group_ids"] = []
        refs["security_group_refs"] = []
    if kwargs.get("too_many_ips"):
        refs["fixed_ips"].append(
            {
                "subnet_id": "uuid-test-subnet",
                "ip_address": "192.168.0.12",
            }
        )
        refs["fixed_ips_refs"].append(
            {
                "subnet_ref": {
                    "name": "test-subnet",
                    "project_name": "test-project",
                    "domain_name": "Default",
                },
                "ip_address": "192.168.0.12",
            }
        )
    return refs


# "Disconnected" variant of Network resource where we make sure not to
# make requests using `conn`.
class ServerPort(server_port.ServerPort):

    def _refs_from_ser(self, conn):
        too_many_ips = len(self.params()["fixed_ips_refs"]) > 1
        return server_port_refs(
            too_many_ips=too_many_ips,
            no_security_groups=not self.params().get("security_group_refs"),
        )

    @staticmethod
    def _refs_from_sdk(conn, sdk_res):
        too_many_ips = len(sdk_res["fixed_ips"]) > 1
        return server_port_refs(
            too_many_ips=too_many_ips,
            no_security_groups=not sdk_res["security_group_ids"],
        )


class TestServerPort(unittest.TestCase):

    def test_serialize_server_port(self):
        sp = ServerPort.from_sdk(None, sdk_server_port())
        params, info = sp.params_and_info()

        self.assertEqual(sp.type(), "openstack.network.ServerPort")
        self.assertEqual(
            params["fixed_ips_refs"],
            [
                {
                    "subnet_ref": {
                        "name": "test-subnet",
                        "project_name": "test-project",
                        "domain_name": "Default",
                    },
                    "ip_address": "192.168.0.11",
                },
            ],
        )
        self.assertEqual(params["network_ref"]["name"], "test-net")
        self.assertEqual(params["allowed_address_pairs"], [])
        self.assertTrue(params["is_port_security_enabled"])
        self.assertEqual(
            params["security_group_refs"],
            [
                {
                    "name": "test-security-group",
                    "project_name": "test-project",
                    "domain_name": "Default",
                },
            ],
        )
        self.assertEqual(info["id"], "uuid-test-server-port")

    def test_security_groups_in_sdk_params(self):
        sp = ServerPort.from_sdk(None, sdk_server_port())
        sdk_params = sp._to_sdk_params(sp._refs_from_ser(None))

        # the SDK maps these onto the `security_groups` and
        # `port_security_enabled` keys of the create_port request
        self.assertEqual(sdk_params["security_group_ids"], ["uuid-test-security-group"])
        self.assertTrue(sdk_params["is_port_security_enabled"])

    def test_serialize_port_security_disabled(self):
        sp = ServerPort.from_sdk(None, sdk_server_port(port_security_disabled=True))
        params = sp.params()

        self.assertFalse(params["is_port_security_enabled"])
        self.assertEqual(params["security_group_refs"], [])

    def test_empty_security_groups_still_sent_to_neutron(self):
        # Neutron assigns the project's `default` group to a port created
        # without an explicit list, so an empty list must NOT be dropped
        # the way an empty allowed_address_pairs list is.
        sp = ServerPort.from_sdk(None, sdk_server_port(port_security_disabled=True))
        sdk_params = sp._to_sdk_params(sp._refs_from_ser(None))

        self.assertIn("security_group_ids", sdk_params)
        self.assertEqual(sdk_params["security_group_ids"], [])
        self.assertFalse(sdk_params["is_port_security_enabled"])

    def test_nova_sdk_params_port_security_disabled(self):
        # Nova applies the server's security groups to every port and
        # refuses the boot request when any network has port security
        # off, so this combination must fail early with guidance.
        sp = ServerPort.from_sdk(None, sdk_server_port(port_security_disabled=True))

        with self.assertRaises(exc.InconsistentState) as caught:
            sp.nova_sdk_params(None)
        self.assertIn("port_creation_mode: neutron", str(caught.exception))

    def test_serialize_allowed_address_pairs(self):
        sp = ServerPort.from_sdk(None, sdk_server_port(allowed_address_pairs=True))
        params = sp.params()

        # sorted by (ip_address, mac_address), MAC-less pair keeps no MAC key
        self.assertEqual(
            params["allowed_address_pairs"],
            [
                {"ip_address": "192.168.0.200"},
                {"ip_address": "192.168.0.200", "mac_address": "fa:16:3e:ab:cd:ef"},
                {"ip_address": "192.168.0.201", "mac_address": "fa:16:3e:ab:cd:ef"},
            ],
        )

    def test_allowed_address_pairs_in_sdk_params(self):
        sp = ServerPort.from_sdk(None, sdk_server_port(allowed_address_pairs=True))
        sdk_params = sp._to_sdk_params(sp._refs_from_ser(None))

        self.assertEqual(
            sdk_params["allowed_address_pairs"],
            sp.params()["allowed_address_pairs"],
        )
        self.assertEqual(sdk_params["mac_address"], "fa:16:3e:ab:cd:ef")

    def test_empty_allowed_address_pairs_not_in_sdk_params(self):
        # an empty list must not be serialized into the create_port call
        sp = ServerPort.from_sdk(None, sdk_server_port())
        sdk_params = sp._to_sdk_params(sp._refs_from_ser(None))

        self.assertNotIn("allowed_address_pairs", sdk_params)

    def test_missing_allowed_address_pairs_is_valid(self):
        # export files written before allowed_address_pairs existed must
        # keep validating and importing
        sp = ServerPort.from_sdk(None, sdk_server_port())
        del sp.params()["allowed_address_pairs"]

        self.assertEqual(sp.data_errors(), [])
        sdk_params = sp._to_sdk_params(sp._refs_from_ser(None))
        self.assertNotIn("allowed_address_pairs", sdk_params)
        self.assertEqual(
            sp.nova_sdk_params(None),
            {"uuid": "uuid-test-net", "fixed_ip": "192.168.0.11"},
        )

    def test_nova_sdk_params(self):
        sp = ServerPort.from_sdk(None, sdk_server_port())
        self.assertEqual(
            sp.nova_sdk_params(None),
            {
                "uuid": "uuid-test-net",
                "fixed_ip": "192.168.0.11",
            },
        )

    def test_nova_sdk_params_too_many_ips(self):
        sp = ServerPort.from_sdk(None, sdk_server_port(too_many_ips=True))
        with self.assertRaises(exc.InconsistentState):
            sp.nova_sdk_params(None)

    def test_nova_sdk_params_allowed_address_pairs(self):
        # Nova cannot set allowed address pairs, refuse rather than
        # silently dropping them.
        sp = ServerPort.from_sdk(None, sdk_server_port(allowed_address_pairs=True))
        with self.assertRaises(exc.InconsistentState):
            sp.nova_sdk_params(None)

    def test_ports_sorted_by_nova_order(self):
        sdk_port_stubs = [
            {
                "fixed_ips": [{"ip_address": "192.168.22.11"}],
                "id": "uuid-test-server-port-2",
            },
            {
                "fixed_ips": [{"ip_address": "192.168.3.11"}],
                "id": "uuid-test-server-port-3",
            },
            {
                "fixed_ips": [{"ip_address": "192.168.111.11"}],
                "id": "uuid-test-server-port-1",
            },
        ]
        sdk_server_stub = {
            "addresses": {
                "net-1": [
                    {
                        "OS-EXT-IPS:type": "fixed",
                        "addr": "192.168.111.11",
                        "version": 4,
                    },
                    {"OS-EXT-IPS:type": "floating", "addr": "10.19.2.50", "version": 4},
                ],
                "net-2": [
                    {"OS-EXT-IPS:type": "fixed", "addr": "192.168.22.11", "version": 4},
                ],
                "net-3": [
                    {"OS-EXT-IPS:type": "fixed", "addr": "192.168.3.11", "version": 4},
                    {"OS-EXT-IPS:type": "floating", "addr": "10.19.2.51", "version": 4},
                ],
            },
        }
        sorted_ports = server_port._ports_sorted_by_nova_order(
            sdk_server_stub, sdk_port_stubs
        )
        sorted_ids = list(map(lambda p: p["id"], sorted_ports))
        self.assertEqual(
            sorted_ids,
            [
                "uuid-test-server-port-1",
                "uuid-test-server-port-2",
                "uuid-test-server-port-3",
            ],
        )
