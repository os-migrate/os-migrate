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
    exc,
    stack_template,
)


# NOTE: address `An export path must fetch the template separately` below in doc strings for class.
class Stack(osm_resource.Resource):
    """
    Create-mode Heat stack.

    The serialized ``params`` carry the whole create request: the HOT
    template dict and its parameter values. Build them with
    ``StackTemplate.build_heat_template()``.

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
        if filters:
            raise exc.Unsupported("filters are not supported stack resources yet.")

        if name_or_id is None or not isinstance(name_or_id, str):
            raise exc.UnexpectedValue("name_or_id", "str", type(name_or_id))

        try:
            return conn.orchestration.find_stack(name_or_id, ignore_missing=True)
        except Exception as e:
            raise exc.NotFoundException(f"Failed to find stack: {e}")

    @staticmethod
    def _create_sdk_res(conn, sdk_params):
        create_params = dict(sdk_params)
        if "server_data" in create_params and "block_device_mapping" in create_params:
            server_data = create_params.pop("server_data")
            block_device_mapping = create_params.pop("block_device_mapping")
            template, parameters = stack_template.StackTemplate.build_heat_template(
                server_data,
                block_device_mapping,
                create_params["name"],
            )
            create_params["template"] = template
            create_params["parameters"] = parameters
        return conn.orchestration.create_stack(**create_params)

    @staticmethod
    def _update_sdk_res(conn, sdk_res, sdk_params):
        return conn.orchestration.update_stack(sdk_res, **sdk_params)
