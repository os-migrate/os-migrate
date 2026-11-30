from __future__ import absolute_import, division, print_function

__metaclass__ = type

try:
    import openstack
    HAS_OPENSTACK = True
    OPENSTACK_SDK_STACK = openstack.orchestration.v1.stack_template.StackTemplate
except ImportError:
    HAS_OPENSTACK = False
    OPENSTACK_SDK_STACK = None

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    const,
    osm_resource,
)

class StackTemplate(osm_resource.Resource):
    resource_type = const.RES_TYPE_STACK
    sdk_class = OPENSTACK_SDK_STACK

    # NOTE: I need to understand how these work before proceeding with code design. 
    info_from_sdk = [
        "stack_id",
        "id",
        "name",
    ]
    params_from_sdk = []

    params_from_refs = []
    sdk_params_from_refs = []

