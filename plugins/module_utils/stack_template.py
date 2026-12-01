from __future__ import absolute_import, division, print_function

__metaclass__ = type

try:
    import openstack
    HAS_OPENSTACK = True
    OPENSTACK_SDK_STACK_TEMPLATE = openstack.orchestration.v1.stack_template.StackTemplate
except ImportError:
    HAS_OPENSTACK = False
    OPENSTACK_SDK_STACK_TEMPLATE = None

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    const,
    osm_resource,
)

class StackTemplate(osm_resource.Resource):
    resource_type = const.RES_TYPE_STACK_TEMPLATE
    sdk_class = OPENSTACK_SDK_STACK_TEMPLATE

    info_from_sdk = [
        "stack_id",
        "id",
        "name",
    ]
    params_from_sdk = []

    params_from_refs = []
    sdk_params_from_refs = []

