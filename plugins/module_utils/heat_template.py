from __future__ import absolute_import, division, print_function

__metaclass__ = type


def build_heat_template(vms_data, stack_name):
    """Build a create-mode HOT template and its parameter values.

    :param vms_data: List of workload dictionaries. Each entry needs
        ``name``, ``boot_volume_id``, ``flavor``, ``network``, and
        ``security_groups``. ``data_volume_ids`` is optional.
    :param stack_name: Stack name used in the template description.
    :returns: ``(template, parameters)``. ``template`` is a HOT dict with
        ``heat_template_version``, ``description``, ``parameters``,
        ``resources``, and ``outputs``. ``parameters`` maps each template
        parameter name to its value.
    :raises NotImplementedError: until the create-mode builder is written.
    """
    # TODO: port the create-mode logic from vmware-migration-kit
    # generate_heat_template.go:
    #   - one external OS::Cinder::Volume per boot and data volume
    #   - one Heat-managed OS::Neutron::Port and OS::Nova::Server per VM
    #   - block_device_mapping_v2 for boot and data volumes
    #   - outputs for each instance ID and port ID
    # Return the dict. Do not write YAML here. The caller serializes it.
    raise NotImplementedError("build_heat_template is not implemented yet.")
