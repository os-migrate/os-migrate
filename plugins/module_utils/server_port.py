from __future__ import absolute_import, division, print_function

__metaclass__ = type

try:
    import openstack
    HAS_OPENSTACK = True
    OPENSTACK_SDK_PORT = openstack.network.v2.port.Port
except ImportError:
    HAS_OPENSTACK = False
    OPENSTACK_SDK_PORT = None

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    exc,
    const,
    reference,
    osm_resource,
)

SERVER_PORT_ORDER_MAX = 1000


def server_ports(conn, sdk_ser):
    # the device_owner part after the colon varies - it is the availability zone
    sdk_ports = filter(
        lambda p: p.get("device_owner", "").startswith("compute:"),
        conn.network.ports(device_id=sdk_ser["id"]),
    )
    return _ports_sorted_by_nova_order(sdk_ser, sdk_ports)


# This function is O(n^3) but we're dealing with very small numbers.
# E.g. even if we had a VM with 20 NICs and each NIC had 20 IPs (which
# is unlikely to ever happen), we'd be looking at 8000 loops max.
def _ports_sorted_by_nova_order(sdk_ser, sdk_ports):
    ordered_ports = list(map(lambda p: [SERVER_PORT_ORDER_MAX, p], sdk_ports))
    nova_ips_sorted = _nova_fixed_ips_sorted(sdk_ser)
    for idx, ip in enumerate(nova_ips_sorted):
        for ordered_port in ordered_ports:
            if _neutron_port_has_fixed_ip(ordered_port[1], ip):
                ordered_port[0] = idx
                continue
    sorted_ports = sorted(ordered_ports, key=lambda ordered_port: ordered_port[0])
    return map(lambda ordered_port: ordered_port[1], sorted_ports)


def _nova_fixed_ips_sorted(sdk_ser):
    ips_sorted = []
    for net in sdk_ser["addresses"]:
        for addr in sdk_ser["addresses"][net]:
            if addr.get("OS-EXT-IPS:type") != "fixed":
                continue
            ips_sorted.append(addr["addr"])
    return ips_sorted


def _neutron_port_has_fixed_ip(sdk_port, ip):
    for addr in sdk_port["fixed_ips"]:
        if addr.get("ip_address") == ip:
            return True
    return False


def _serialized_allowed_address_pairs(sdk_allowed_address_pairs):
    """Normalize SDK allowed address pairs of a port into plain dicts.

    A pair without a MAC address is kept MAC-less, which makes Neutron
    match the pair on any MAC rather than pinning it to a MAC which may
    not exist in the destination cloud.

    Returns: list of dicts, sorted for stable serialization
    """
    pairs = []
    for sdk_pair in sdk_allowed_address_pairs or []:
        pair = {"ip_address": sdk_pair.get("ip_address")}
        mac_address = sdk_pair.get("mac_address")
        if mac_address:
            pair["mac_address"] = mac_address
        pairs.append(pair)
    # Neutron doesn't guarantee a stable order, sort so that repeated
    # exports of an unchanged port don't produce spurious diffs.
    return sorted(
        pairs,
        key=lambda pair: (pair["ip_address"] or "", pair.get("mac_address") or ""),
    )


class ServerPort(osm_resource.Resource):

    resource_type = const.RES_TYPE_SERVER_PORT
    sdk_class = OPENSTACK_SDK_PORT

    info_from_sdk = [
        "id",
        "device_owner",
        "device_id",
    ]
    params_from_refs = [
        "fixed_ips_refs",
        "network_ref",
        "security_group_refs",
    ]
    params_from_sdk = [
        "binding_profile",
        "binding_vnic_type",
        "is_port_security_enabled",
        "mac_address",
    ]
    # `allowed_address_pairs` is deliberately kept out of
    # `params_from_sdk` (it is serialized by `from_sdk` instead) so that
    # it isn't a required param. Export files written before this param
    # existed would otherwise fail validation, and a port without the
    # param simply has no pairs.
    sdk_params_from_params = params_from_sdk + ["allowed_address_pairs"]
    sdk_params_from_refs = [
        "fixed_ips",
        "network_id",
        "security_group_ids",
    ]
    # An empty list of pairs is equivalent to not asking for any.
    # NOTE: `security_group_ids` must NOT be skipped when empty. Neutron
    # assigns the project's `default` group to a port created without an
    # explicit list, so an empty list has to be sent to get a port with
    # no security groups at all.
    skip_falsey_sdk_params = ["allowed_address_pairs"]

    @classmethod
    def from_sdk(cls, conn, sdk_resource):
        obj = super(ServerPort, cls).from_sdk(conn, sdk_resource)
        # the part after the colon varies - it is the availability zone
        if not sdk_resource["device_owner"].startswith("compute:"):
            raise exc.UnexpectedValue(
                "device_owner", "compute:*", sdk_resource["device_owner"]
            )
        obj.params()["allowed_address_pairs"] = _serialized_allowed_address_pairs(
            sdk_resource["allowed_address_pairs"]
        )
        # Neutron doesn't guarantee a stable order of the security
        # groups of a port, sort for stable serialization.
        obj._sort_param(
            "security_group_refs", by_keys=["name", "project_name", "domain_name"]
        )
        return obj

    def create_or_update(self, conn, filters=None):
        refs = self._refs_from_ser(conn)
        sdk_params = self._to_sdk_params(refs)

        # creation using neutron, NOTE: add update method
        sdk_port = conn.network.create_port(**sdk_params)
        return {"port": sdk_port["id"]}

    def nova_sdk_params(self, conn):
        refs = self._refs_from_ser(conn)

        if self.params().get("is_port_security_enabled") is False:
            message = (
                "Port creation via Nova applies the server's security groups to "
                f"every port, but the port on network '{refs['network_ref'].get('name', '')}' "
                "has port security disabled, which Nova refuses to combine with "
                "security groups. Use 'port_creation_mode: neutron' in the workload "
                "migration params."
            )
            raise exc.InconsistentState(message)

        if self.params().get("allowed_address_pairs"):
            message = (
                "Port creation via Nova cannot set allowed address pairs, but on network "
                f"'{refs['network_ref'].get('name', '')}' the port has these pairs: "
                f"{self.params()['allowed_address_pairs']}. Use "
                "'port_creation_mode: neutron' in the workload migration params."
            )
            raise exc.InconsistentState(message)

        if len(refs["fixed_ips"]) != 1:
            message = (
                "Using simple port creation via Nova is only supported for a single "
                f"IP address per port, but on network '{refs['network_ref'].get('name', '')}' "
                f"it has these addresses: {refs['fixed_ips_refs']}."
            )
            raise exc.InconsistentState(message)

        return {
            "uuid": refs["network_id"],
            "fixed_ip": refs["fixed_ips"][0]["ip_address"],
        }

    @staticmethod
    def _refs_from_sdk(conn, sdk_res):
        refs = {}

        refs["fixed_ips"] = sdk_res["fixed_ips"]
        refs["fixed_ips_refs"] = []
        for fixed_ip in sdk_res["fixed_ips"]:
            refs["fixed_ips_refs"].append(
                {
                    "ip_address": fixed_ip["ip_address"],
                    "subnet_ref": reference.subnet_ref(conn, fixed_ip["subnet_id"]),
                }
            )
        refs["network_id"] = sdk_res["network_id"]
        refs["network_ref"] = reference.network_ref(conn, sdk_res["network_id"])

        refs["security_group_ids"] = list(sdk_res["security_group_ids"] or [])
        refs["security_group_refs"] = [
            reference.security_group_ref(conn, sec_group_id)
            for sec_group_id in refs["security_group_ids"]
        ]

        return refs

    def _refs_from_ser(self, conn):
        refs = {}
        params = self.params()

        refs["fixed_ips_refs"] = params["fixed_ips_refs"]
        refs["fixed_ips"] = []
        for fixed_ip in params["fixed_ips_refs"]:
            refs["fixed_ips"].append(
                {
                    "ip_address": fixed_ip["ip_address"],
                    "subnet_id": reference.subnet_id(conn, fixed_ip["subnet_ref"]),
                }
            )
        refs["network_ref"] = params["network_ref"]
        refs["network_id"] = reference.network_id(conn, params["network_ref"])

        refs["security_group_refs"] = params["security_group_refs"]
        refs["security_group_ids"] = [
            reference.security_group_id(conn, sec_group_ref)
            for sec_group_ref in params["security_group_refs"]
        ]

        return refs
