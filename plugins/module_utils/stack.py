from __future__ import absolute_import, division, print_function

__metaclass__ = type

try:
    import openstack
    HAS_OPENSTACK = True
    OPENSTACK_SDK_STACK = openstack.orchestration.v1.stack.Stack
except ImportError:
    HAS_OPENSTACK = False
    OPENSTACK_SDK_STACK = None

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    const,
    osm_resource,
)

class Stack(osm_resource.Resource):
    resource_type = const.RES_TYPE_STACK
    sdk_class = OPENSTACK_SDK_STACK

    info_from_sdk = [
        "id",
        "name",
    ]
    params_from_sdk = [
        "description",
        "disable_rollback",
        "parameters",
        "stack_name",
        "template",
    ]
    params_from_refs = [
        "template_ref",
    ]
    pass