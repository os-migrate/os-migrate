#!/usr/bin/python


from __future__ import absolute_import, division, print_function

__metaclass__ = type

ANSIBLE_METADATA = {
    "metadata_version": "1.1",
    "status": ["preview"],
    "supported_by": "community",
}

DOCUMENTATION = r"""
---
module: import_workload_create_stack
short_description: Create a Heat stack for a migrated OpenStack workload
extends_documentation_fragment:
  - os_migrate.os_migrate.openstack
version_added: "1.0.0"
author: "OpenStack tenant migration tools (@os-migrate)"
description:
  - Build a Heat Orchestration Template from a migrated workload and destination
    block device mapping, write it to disk, validate it, create the Heat stack,
    and poll until CREATE_COMPLETE.
options:
  data:
    description: Serialized server data from an OS-Migrate workloads YAML file.
    required: true
    type: dict
  block_device_mapping:
    description: Destination block_device_mapping_v2 list from volume transfer.
    required: true
    type: list
    elements: dict
  stack_name:
    description: Target Heat stack name on the destination OpenStack cloud.
    required: true
    type: str
  template_path:
    description: Destination file path for the generated HOT YAML template.
    required: true
    type: str
  timeout:
    description: Polling timeout in seconds for the stack to reach CREATE_COMPLETE.
    type: int
    default: 1800
"""

EXAMPLES = r"""
- name: Create destination stack
  os_migrate.os_migrate.import_workload_create_stack:
    cloud: dst
    data: "{{ item }}"
    block_device_mapping: "{{ transfer.block_device_mapping | default([]) }}"
    stack_name: "os-migrate-{{ item.params.name }}"
    template_path: "{{ data_dir }}/heat_templates/{{ item.params.name }}.yaml"
    timeout: 1800
"""

RETURN = r"""
stack_id:
  description: ID of the destination Heat stack.
  returned: On success
  type: str
  sample: 059635b7-451f-4a64-978a-7c2e9e4c15ff
stack_name:
  description: Name of the destination Heat stack.
  returned: On success
  type: str
  sample: os-migrate-vm1
stack:
  description: Serialized OS-Migrate Stack resource data.
  returned: On success
  type: dict
  sample:
    type: openstack.orchestration.Stack
template_path:
  description: Path where the generated HOT YAML file was written.
  returned: On success
  type: str
  sample: /tmp/os-migrate/heat_templates/vm1.yaml
"""

from pathlib import Path
import re
import time

try:
    import openstack
    import yaml
    HAS_YAML = True
    HAS_OPENSTACK = True
    OPENSTACK_SDK_EXCEPTION = openstack.exceptions.SDKException
except ImportError:
    HAS_OPENSTACK = False
    HAS_YAML = False

    class _MissingOpenStackSDKException(Exception):
        pass

    OPENSTACK_SDK_EXCEPTION = _MissingOpenStackSDKException

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.os_migrate.os_migrate.plugins.module_utils import (
    exc,
    os_auth,
    stack,
    stack_template,
)

STACK_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
DEFAULT_TIMEOUT = 1800
DEFAULT_POLL_INTERVAL = 5
COMPLETE_STATUS = "CREATE_COMPLETE"
TERMINAL_FAILURE_STATUSES = frozenset(
    {"CREATE_FAILED", "ROLLBACK_COMPLETE", "ROLLBACK_FAILED", "DELETE_COMPLETE"}
)
_HANDLED_ERRORS = (
    ValueError,
    OSError,
    exc.SDKException,
    exc.UnexpectedValue,
    exc.Unsupported,
    exc.CannotConverge,
    OPENSTACK_SDK_EXCEPTION,
)


def _validate_stack_name(stack_name):
    """Fail fast when stack_name violates Heat naming rules."""
    if not isinstance(stack_name, str) or not STACK_NAME_PATTERN.match(stack_name):
        raise ValueError(
            f"Invalid Heat stack name {stack_name!r}: "
            "must start with a letter and contain only [A-Za-z0-9_.-]."
        )


def _validate_workload_data(data):
    """Collect all missing or malformed workload fields before Heat API calls."""
    if not isinstance(data, dict):
        raise ValueError("Invalid workload data: expected a dict.")
    params = data.get("params")
    if not isinstance(params, dict):
        raise ValueError("Invalid workload data: missing required 'params' dict.")

    errors = []
    name = params.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("missing required 'params.name'")
    flavor_ref = params.get("flavor_ref")
    if not isinstance(flavor_ref, dict) or not flavor_ref.get("name"):
        errors.append("missing required 'params.flavor_ref.name'")

    ports = params.get("ports")
    if isinstance(ports, list) and ports:
        p_params = ports[0].get("params") if isinstance(ports[0], dict) else None
        net_ref = p_params.get("network_ref") if isinstance(p_params, dict) else None
        if not isinstance(net_ref, dict) or not net_ref.get("name"):
            errors.append("missing required 'params.ports[0].params.network_ref.name'")
    else:
        errors.append("missing required non-empty 'params.ports'")

    sg_refs = params.get("security_group_refs")
    if isinstance(sg_refs, list) and sg_refs:
        if not isinstance(sg_refs[0], dict) or not sg_refs[0].get("name"):
            errors.append("missing required 'params.security_group_refs[0].name'")
    else:
        errors.append("missing required non-empty 'params.security_group_refs'")

    if errors:
        raise ValueError("Invalid workload data: " + "; ".join(errors))


def _write_template_file(template_path, template):
    """Write the generated HOT dict as YAML, creating missing parent directories."""
    path = Path(template_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            yaml.safe_dump(template, handle, sort_keys=False)
    except OSError as err:
        raise OSError(
            f"Failed to write Heat template to '{template_path}': {err}"
        ) from err


def _poll_stack_create(
    conn, stack_ref, stack_name, timeout,
    poll_interval=DEFAULT_POLL_INTERVAL, clock=time.monotonic, sleep=time.sleep,
):
    """Poll Heat get_stack until CREATE_COMPLETE, terminal failure, or timeout."""
    deadline = clock() + timeout
    last_status = "UNKNOWN"
    while True:
        current = conn.orchestration.get_stack(stack_ref)
        status = getattr(current, "status", None) or "UNKNOWN"
        status_reason = getattr(current, "status_reason", "") or ""
        last_status = status
        if status == COMPLETE_STATUS:
            return current
        if status in TERMINAL_FAILURE_STATUSES:
            raise exc.CannotConverge(
                f"Stack '{stack_name}' failed with status '{status}': {status_reason}"
            )
        remaining = deadline - clock()
        if remaining <= 0:
            raise exc.CannotConverge(
                f"Timed out after {timeout}s waiting for stack '{stack_name}' "
                f"to reach {COMPLETE_STATUS}; last observed status: '{last_status}'."
            )
        sleep(min(poll_interval, remaining))


def _stack_result(conn, sdk_stack, stack_name, template_path, changed):
    return {
        "changed": changed,
        "stack_id": sdk_stack.id,
        "stack_name": sdk_stack.name or stack_name,
        "stack": stack.Stack.from_sdk(conn, sdk_stack).data,
        "template_path": str(template_path),
    }


def create_workload_stack(
    conn, data, block_device_mapping, stack_name, template_path,
    timeout=DEFAULT_TIMEOUT, poll_interval=DEFAULT_POLL_INTERVAL,
    clock=time.monotonic, sleep=time.sleep,
):
    """Validate inputs, enforce idempotency, write HOT YAML, and create the stack."""
    _validate_stack_name(stack_name)
    _validate_workload_data(data)
    template, parameters = stack_template.StackTemplate.build_heat_template(
        data, block_device_mapping, stack_name
    )

    existing = stack.Stack._find_sdk_res(conn, stack_name)
    if existing is not None:
        if existing.status == COMPLETE_STATUS:
            return _stack_result(conn, existing, stack_name, template_path, False)
        raise exc.CannotConverge(
            f"Stack '{stack_name}' already exists in status "
            f"'{existing.status}': {existing.status_reason}"
        )

    _write_template_file(template_path, template)
    conn.orchestration.validate_template(template=template)
    created = stack.Stack._create_sdk_res(
        conn, {"name": stack_name, "template": template, "parameters": parameters}
    )
    final_stack = _poll_stack_create(
        conn, created.id or stack_name, stack_name, timeout=timeout,
        poll_interval=poll_interval, clock=clock, sleep=sleep,
    )
    return _stack_result(conn, final_stack, stack_name, template_path, True)


def run_module():
    argument_spec = os_auth.openstack_full_argument_spec(
        data=dict(type="dict", required=True),
        block_device_mapping=dict(type="list", required=True, elements="dict"),
        stack_name=dict(type="str", required=True),
        template_path=dict(type="str", required=True),
        timeout=dict(type="int", default=DEFAULT_TIMEOUT),
    )
    module = AnsibleModule(argument_spec=argument_spec)
    conn = os_auth.get_connection(module)
    try:
        result = create_workload_stack(
            conn,
            data=module.params["data"],
            block_device_mapping=module.params["block_device_mapping"],
            stack_name=module.params["stack_name"],
            template_path=module.params["template_path"],
            timeout=module.params["timeout"],
        )
    except exc.SDKException as err:
        module.fail_json(msg=str(err))
        return
    module.exit_json(**result)


def main():
    run_module()


if __name__ == "__main__":
    main()
