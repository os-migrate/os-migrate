from __future__ import absolute_import, division, print_function

__metaclass__ = type

TEMPLATE_VERSION = "2015-04-30"


class StackTemplate(object):
    @staticmethod
    def build_heat_template(server_data, block_device_mapping, stack_name):
        """
        :param server_data: Serialized workload. The method reads
            ``params.name``, ``params.flavor_ref.name``, the first port
            ``network_ref.name``, and the first ``security_group_refs`` name.
        :param block_device_mapping: Destination volumes. The entry with
            ``boot_index`` 0 is the boot volume. Each other entry that has a
            ``uuid`` is a data volume, in list order.
        :param stack_name: Stack name included in the template description.
        :returns: ``(template, parameters)``. ``template`` is a HOT dict.
            ``parameters`` maps each template parameter name to its value.
            Volume UUIDs are in ``parameters``. Resources use ``get_param``
            and ``get_resource``.
        """
        params = server_data.get("params")
        name = params.get("name")
        flavor = params.get("flavor_ref").get("name")

        network = None
        ports = params.get("ports")
        if ports:
            port_params = ports[0].get("params")
            if isinstance(port_params, dict):
                network_ref = port_params.get("network_ref")
                if isinstance(network_ref, dict):
                    network = network_ref.get("name")

        security_group_name = None
        security_group_refs = params.get("security_group_refs")
        if security_group_refs:
            security_group_name = security_group_refs[0].get("name")

        boot_uuid = None
        data_uuids = []
        if block_device_mapping:
            for entry in block_device_mapping:
                volume_uuid = entry.get("uuid")
                if entry.get("boot_index") == 0 and boot_uuid is None:
                    boot_uuid = volume_uuid
                else:
                    data_uuids.append(volume_uuid)
        if boot_uuid is None:
            raise ValueError("boot volume is missing")

        safe = name.replace("-", "_").replace(".", "_")
        boot_param = "{0}_boot_volume_id".format(safe)
        boot_resource = "{0}_boot_volume".format(safe)
        port_resource = "{0}_port".format(safe)
        instance_resource = "{0}_instance".format(safe)

        parameters = {boot_param: boot_uuid}
        parameter_schema = {
            boot_param: {
                "type": "string",
                "description": "Boot volume ID for {0}".format(name),
            },
        }
        resources = {
            boot_resource: {
                "type": "OS::Cinder::Volume",
                "external_id": {"get_param": boot_param},
            },
        }
        block_devices = [
            {
                "volume_id": {"get_resource": boot_resource},
                "boot_index": 0,
                "delete_on_termination": False,
            },
        ]
        for index, volume_uuid in enumerate(data_uuids):
            data_param = "{0}_data_volume_{1}_id".format(safe, index)
            data_resource = "{0}_data_volume_{1}".format(safe, index)
            parameters[data_param] = volume_uuid
            parameter_schema[data_param] = {
                "type": "string",
                "description": "Data volume {0} ID for {1}".format(index, name),
            }
            resources[data_resource] = {
                "type": "OS::Cinder::Volume",
                "external_id": {"get_param": data_param},
            }
            block_devices.append(
                {
                    "volume_id": {"get_resource": data_resource},
                    "boot_index": index + 1,
                    "delete_on_termination": False,
                }
            )

        parameter_schema["security_group_id"] = {
            "type": "string",
            "description": "Security group ID for instances",
        }
        if security_group_name is not None:
            parameters["security_group_id"] = security_group_name

        resources[port_resource] = {
            "type": "OS::Neutron::Port",
            "properties": {
                "network": network,
                "security_groups": [{"get_param": "security_group_id"}],
            },
        }
        resources[instance_resource] = {
            "type": "OS::Nova::Server",
            "properties": {
                "name": name,
                "flavor": flavor,
                "block_device_mapping_v2": block_devices,
                "networks": [{"port": {"get_resource": port_resource}}],
            },
        }

        template = {
            "heat_template_version": TEMPLATE_VERSION,
            "description": (
                "Migrated workloads managed by os-migrate "
                "(Stack - {0})"
            ).format(stack_name),
            "parameters": parameter_schema,
            "resources": resources,
            "outputs": {
                "{0}_instance_id".format(safe): {
                    "description": "Instance ID for {0}".format(name),
                    "value": {"get_resource": instance_resource},
                },
                "{0}_port_id".format(safe): {
                    "description": "Port ID for {0}".format(name),
                    "value": {"get_resource": port_resource},
                },
            },
        }
        return template, parameters
