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
    """Create-mode Heat stack.

    The serialized ``params`` carry the whole create request: the HOT
    template dict and its parameter values. Build them with
    ``heat_template.build_heat_template()``.

    Wrap mode is out of scope. It needs discovery of existing servers, ports,
    and volumes, and a different template shape.

    Heat does not return the template on a stack GET. ``from_sdk`` therefore
    leaves ``params.template`` as ``None``. An export path must fetch the
    template separately, for example with ``get_stack_template``.
    """

    resource_type = const.RES_TYPE_STACK
    sdk_class = OPENSTACK_SDK_STACK

    info_from_sdk = [
        "created_at",
        "id",
        "status",
        "status_reason",
        "updated_at",
    ]
    params_from_sdk = [
        "description",
        "is_rollback_disabled",
        "name",
        "parameters",
        "template",
        "timeout_mins",
    ]
    params_from_refs = []
    sdk_params_from_refs = []

    @staticmethod
    def _find_sdk_res(conn, name_or_id, filters=None):
        # Heat looks stacks up by name or ID. The base create_or_update()
        # passes `filters`, but the SDK find call has no filter argument.
        # TODO: decide whether filters should be applied after the lookup.
        return conn.orchestration.find_stack(name_or_id, ignore_missing=True)

    @staticmethod
    def _create_sdk_res(conn, sdk_params):
        # TODO: call conn.orchestration.create_stack(**sdk_params).
        # `sdk_params` already carries name, template, parameters,
        # timeout_mins, description, and is_rollback_disabled.
        raise NotImplementedError("Stack._create_sdk_res is not implemented yet.")

    @staticmethod
    def _update_sdk_res(conn, sdk_res, sdk_params):
        # TODO: call conn.orchestration.update_stack(sdk_res, **sdk_params).
        # A real update must resend the template and the parameter values.
        raise NotImplementedError("Stack._update_sdk_res is not implemented yet.")
