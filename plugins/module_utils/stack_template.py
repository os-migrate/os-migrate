from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    const,
    osm_resource,
    exc
)

import os
from typing import List, Dict

HAS_OPENSTACK = False
OPENSTACK_SDK_STACK_TEMPLATE = None
TEMPLATE_VERSION = "2015-04-30"
TEMPLATE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class StackTemplateController(osm_resource.Resource):
    # NOTE: this controller class is used to create and update a stack template
    # standard sdk resource classes are read-only and referenced by stack_id.
    resource_type = const.RES_TYPE_STACK_TEMPLATE
    sdk_class = OPENSTACK_SDK_STACK_TEMPLATE
    info_from_sdk = None
    params_from_sdk = None
    params_from_refs = None
    sdk_params_from_refs = None

    @staticmethod
    def _find_sdk_res(conn, name_or_id):
        """
        for HAS_OPENSTACK=True
        resource uses stack client to manage StackTemplate instances
        """
        raise exc.Unsupported("HAS_OPENSTACK is False for StackTemplateController, use stack client instead.")

    @staticmethod
    def create_or_update(vms_data: List[Dict], stack_name: str) -> Dict:
        """Build a create-mode HOT template and its parameter values.

        :param vms_data: List of workload dictionaries. Each entry needs
            ``name``, ``boot_volume_id``, ``flavor``, ``network``, and
            ``security_groups``. ``data_volume_ids`` is optional.
        :param stack_name: Stack name used in the template description.
        :returns: ``(template, parameters)``. ``template`` is a HOT dict with
            ``heat_template_version``, ``description``, ``parameters``,
            ``resources``, and ``outputs``. ``parameters`` maps each template
            parameter name to its value.
        """
        # TODO: port the create-mode logic from vmware-migration-kit
        # generate_heat_template.go:
        #   - one external OS::Cinder::Volume per boot and data volume
        #   - one Heat-managed OS::Neutron::Port and OS::Nova::Server per VM
        #   - block_device_mapping_v2 for boot and data volumes
        #   - outputs for each instance ID and port ID
        # Return the dict. Do not write YAML here. The caller serializes it.


        # A list of vm data and stack name are required 
        # The function should return a dictionary which we'll use to map to template parameters
        # what are the eexisting template parameters in a heat file to date? 
        # follow-up notes: 
            # why does the caller serialize it instead of using yaml modules, can we improve this design? 
            # ouputs for instance/port id? Whats the format? 

        if vms_data or stack_name is None: 
            return
        
        template = dict()
        template['heat_template_version'] = TEMPLATE_VERSION
        template['resources'] = []
        template['description'] = "os-migrate generated heat template"

        for vm in vms_data:
            if vm is None:
                return
            # TODO: validate vm data matches the vm data struct in vmware for os-migrate
            template["resources"].append({
                "name": vm["name"],
                "boot_volume_id": vm["boot_volume_id"],
                "flavor": vm["flavor"],
                "network": vm["network"],
                "instance_id": vm["instance_id"],
                "security_groups": vm["security_groups"],
                "data_volume_ids": vm["data_volume_ids"],
                "port_ids": vm["port_ids"],
            })
        
        print(f"Stack template generated at {TEMPLATE_DIR}")
        return template