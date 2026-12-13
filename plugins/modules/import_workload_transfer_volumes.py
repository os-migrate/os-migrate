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
module: import_workload_transfer_volumes

short_description: Create destination volumes and transfer source data.

extends_documentation_fragment:
  - os_migrate.os_migrate.openstack

version_added: "2.9.0"

author: "OpenStack tenant migration tools (@os-migrate)"

description:
  - "Connect to the destination cloud to create new volumes, and copy data from the source cloud."

options:
  auth:
    description:
      - Required if 'cloud' param not used
    required: false
    type: dict
  auth_type:
    description:
      - Auth type plugin for destination OpenStack cloud. Can be omitted if using password authentication.
    required: false
    type: str
  region_name:
    description:
      - Destination OpenStack region name. Can be omitted if using default region.
    required: false
    type: str
  cloud:
    description:
      - Cloud resource from clouds.yml
      - Required if 'auth' param not used
    required: false
    type: raw
  validate_certs:
    description:
      - Validate HTTPS certificates when logging in to OpenStack.
    required: false
    type: bool
  conversion_host:
    description:
      - Dictionary with information about the destination conversion host (address, status, name, id)
    required: true
    type: dict
  data:
    description:
      - Data structure with server parameters as loaded from OS-Migrate workloads YAML file.
    required: true
    type: dict
  log_file:
    description:
      - Path to store a log file for this conversion process.
    required: false
    type: str
  src_conversion_host_address:
    description:
      - Require IP address of the source conversion host.
      - This is used by the destination conversion host to initiate data transfer.
    required: true
    type: str
  ssh_key_path:
    description:
      - Path to an SSH private key authorized on the destination cloud.
    required: true
    type: str
  ssh_user:
    description:
      - The SSH user to connect to the conversion hosts.
      - Provided by the import_workloads_export_volumes module.
    required: true
    type: str
  state_file:
    description:
      - Path to store a transfer progress file for this conversion process.
    required: false
    type: str
  dst_conversion_host_address:
    description:
      - Optional IP address of the destination conversion host. Without this, the
        plugin will use the 'access_ipv4' property of the conversion host instance.
    required: false
    type: str
  transfer_uuid:
    description:
      - A UUID used to keep track of this tranfer's resources on the conversion hosts.
      - Provided by the import_workloads_export_volumes module.
    required: true
    type: str
  volume_map:
    description:
      - Dictionary providing information about the volumes to transfer.
      - Provided by the import_workloads_export_volumes module.
    required: true
    type: dict
  timeout:
    description:
      - Timeout for long running operations, in seconds.
    required: false
    default: 1800
    type: int
  use_nbdkit_direct:
    description:
      - When true, consume volume data directly from an nbdkit socket instead of using source conversion host.
      - Bypasses SSH forwarding and source conversion host export process.
    required: false
    default: false
    type: bool
  nbdkit_socket_uri:
    description:
      - NBD socket URI to connect to when use_nbdkit_direct is true.
      - Format can be nbd://host:port or nbd+unix:///path/to/socket or nbd+ssh://user@host/export.
      - Required when use_nbdkit_direct is true.
    required: false
    type: str
  nbdkit_export_name:
    description:
      - NBD export name to use when connecting to the nbdkit socket.
      - Optional, used when the nbdkit server requires an export name.
    required: false
    type: str
  nbdcopy_connections:
    description:
      - Number of parallel NBD connections nbdcopy uses (nbdcopy --connections).
      - Requires qemu-nbd to accept multiple connections (qemu-nbd -e/--shared).
      - Leave unset to use nbdcopy's default.
    required: false
    type: int
  nbdcopy_requests:
    description:
      - Maximum number of in-flight requests per nbdcopy connection (nbdcopy --requests).
      - Leave unset to use nbdcopy's default.
    required: false
    type: int
  nbdcopy_request_size:
    description:
      - Size in bytes of each nbdcopy request (nbdcopy --request-size).
      - Leave unset to use nbdcopy's default.
    required: false
    type: int
"""

EXAMPLES = r"""
main.yml:

  - name: validate loaded resources
    os_migrate.os_migrate.validate_resource_files:
      paths:
        - "{{ os_migrate_data_dir }}/workloads.yml"
    register: workloads_file_validation
    when: import_workloads_validate_file

  - name: read workloads resource file
    os_migrate.os_migrate.read_resources:
      path: "{{ os_migrate_data_dir }}/workloads.yml"
    register: read_workloads

  - name: get source conversion host address
    os_migrate.os_migrate.os_conversion_host_info:
      auth:
        auth_url: https://src-osp:13000/v3
        username: migrate
        password: migrate
        project_domain_id: default
        project_name: migration-source
        user_domain_id: default
      server_id: ce4dda96-5d8e-4b67-aee2-9845cdc943fe
    register: os_src_conversion_host_info

  - name: get destination conversion host address
    os_migrate.os_migrate.os_conversion_host_info:
      auth:
        auth_url: https://dest-osp:13000/v3
        username: migrate
        password: migrate
        project_domain_id: default
        project_name: migration-destination
        user_domain_id: default
      server_id: 2d2afe57-ace5-4187-8fca-5f10f9059ba1
    register: os_dst_conversion_host_info

  - name: import workloads
    include_tasks: workload.yml
    loop: "{{ read_workloads.resources }}"


workload.yml:

  - name: transfer volumes to destination
    os_migrate.os_migrate.import_workload_transfer_volumes:
      auth: "{{ os_migrate_dst_auth }}"
      auth_type: "{{ os_migrate_dst_auth_type | default(omit) }}"
      region_name: "{{ os_migrate_dst_region_name | default(omit) }}"
      validate_certs: "{{ os_migrate_dst_validate_certs | default(omit) }}"
      ca_cert: "{{ os_migrate_dst_ca_cert | default(omit) }}"
      client_cert: "{{ os_migrate_dst_client_cert | default(omit) }}"
      client_key: "{{ os_migrate_dst_client_key | default(omit) }}"
      data: "{{ item }}"
      conversion_host: "{{ os_dst_conversion_host_info.openstack_conversion_host }}"
      ssh_key_path: "{{ os_migrate_conversion_keypair_private_path }}"
      ssh_user: "{{ os_migrate_conversion_host_ssh_user }}"
      transfer_uuid: "{{ exports.transfer_uuid }}"
      src_conversion_host_address: "{{ os_src_conversion_host_info.openstack_conversion_host.address }}"
      volume_map: "{{ exports.volume_map }}"
      state_file: "{{ os_migrate_data_dir }}/{{ item.params.name }}.state"
      log_file: "{{ os_migrate_data_dir }}/{{ item.params.name }}.log"
    register: volume_map
"""

RETURN = r"""
block_device_mapping:
  description:
    - A block_device_mapping_v2 structure for use in OpenStack's create_server().
    - Used to attach destination volumes to the new instance in the right order.
  returned: Only after successfully transferring volumes from the source cloud.
  type: dict
  sample: [{'boot_index': -1, 'delete_on_termination': false, 'destination_type': 'volume',
          'device_name': 'vdb', 'source_type': 'volume', 'uuid': '65d9f006-a4e2-46ba-a082-700549d8635a'}]
volume_map:
  description:
    - Updated mapping of source volume devices to NBD export URLs.
    - Takes the input volume_map and fills out the destination-specific fields.
  returned: Only after successfully transferring volumes from the source cloud.
  type: dict
  sample:
    "volume_map": {
        "/dev/vda": {
            "bootable": true,
            "dest_dev": "/dev/vdc",
            "dest_id": "3b7a57d7-8210-47f9-b592-a6627ae52d13",
            "image_id": null,
            "image_metadata": {"hw_firmware_type": "uefi", "hw_machine_type": "q35"},
            "name": "migration-vm-boot",
            "port": 49196,
            "progress": 100.0,
            "size": 10,
            "snap_id": "564398da-3e39-462d-93aa-aa5b7ea8ea61",
            "source_dev": "/dev/vdat",
            "source_id": "059635b7-451f-4a64-978a-7c2e9e4c15ff",
            "url": "nbd://localhost:49180/9b8a64b3-c976-4103-b34e-995e4ab9f57b"
        }
    }

"""

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.os_migrate.os_migrate.plugins.module_utils import os_auth
from ansible_collections.os_migrate.os_migrate.plugins.module_utils import server

from ansible_collections.os_migrate.os_migrate.plugins.module_utils.volume_common import (
    OpenstackVolumeTransfer,
    DEFAULT_TIMEOUT,
    QEMU_PROGRESS_RE,
)


def apply_nbdkit_disks_to_volume_map(volume_map, nbdkit_disks, server_name, log=None):
    """
    Update or create volume_map entries from an nbdkit_disks list.
    Returns the updated volume_map (mutates in place).
    """
    for disk in nbdkit_disks:
        device = disk["device"]
        uri = disk["uri"]
        size = disk["size"]
        bootable = disk.get("bootable", False)
        port = disk["port"]

        if log is not None:
            log.info(
                "Disk %s: URI=%s, size=%dGB, bootable=%s",
                device,
                uri,
                size,
                bootable,
            )

        if device in volume_map:
            volume_map[device]["url"] = uri
            volume_map[device]["port"] = port
            volume_map[device]["size"] = size
            volume_map[device]["bootable"] = bootable
        else:
            volume_map[device] = {
                "url": uri,
                "port": port,
                "size": size,
                "bootable": bootable,
                "dest_dev": None,
                "dest_id": None,
                "image_id": None,
                "name": f"{server_name}-{device.split('/')[-1]}",
                "progress": 0.0,
                "snap_id": None,
                "source_dev": None,
                "source_id": None,
            }
    return volume_map


class OpenStackDestinationVolume(OpenstackVolumeTransfer):
    def __init__(
        self,
        openstack_connection,
        destination_conversion_host_id,
        ssh_key_path,
        ssh_user,
        transfer_uuid,
        source_conversion_host_address,
        volume_map,
        ser_server,
        destination_conversion_host_address=None,
        state_file=None,
        log_file=None,
        timeout=DEFAULT_TIMEOUT,
        use_nbdkit_direct=False,
        nbdkit_socket_uri=None,
        nbdkit_export_name=None,
        nbdcopy_connections=None,
        nbdcopy_requests=None,
        nbdcopy_request_size=None,
    ):

        super().__init__(
            openstack_connection,
            destination_conversion_host_id,
            ssh_key_path,
            ssh_user,
            transfer_uuid,
            conversion_host_address=destination_conversion_host_address,
            state_file=state_file,
            log_file=log_file,
            timeout=timeout,
        )

        # Required unique parameters:
        # source_conversion_host_address: Source conversion host IP address for
        #                                 direct connection from destination.
        # volume_map: Volume map returned by export_volumes module
        self.source_conversion_host_address = source_conversion_host_address
        self.volume_map = volume_map

        # Match for qemu_img progress percentage
        self.qemu_progress_re = QEMU_PROGRESS_RE

        # SSH tunnel process
        self.forwarding_process = None
        self.forwarding_process_command = None

        self.ser_server = ser_server

        # NBDkit direct socket mode
        self.use_nbdkit_direct = use_nbdkit_direct
        self.nbdkit_socket_uri = nbdkit_socket_uri
        self.nbdkit_export_name = nbdkit_export_name

        # Optional nbdcopy tuning (None -> use nbdcopy defaults)
        self.nbdcopy_connections = nbdcopy_connections
        self.nbdcopy_requests = nbdcopy_requests
        self.nbdcopy_request_size = nbdcopy_request_size

    def _setup_nbdkit_disks_urls(self, nbdkit_disks):
        """
        Set up volume URLs from nbdkit_disks list (multi-disk support).
        Each disk has its own nbdkit process and URI.
        """
        self.log.info("Setting up multi-disk nbdkit URLs...")
        self.log.info("Number of disks: %d", len(nbdkit_disks))
        server_name = self.ser_server.params()["name"]
        self.volume_map = apply_nbdkit_disks_to_volume_map(
            self.volume_map, nbdkit_disks, server_name, log=self.log
        )

    def transfer_exports(self):
        # A single workload can carry both local hypervisor disks (nbdcopy) and
        # attached Cinder volumes (conversion host / qemu-img convert). Route
        # each disk through its own transfer method, falling back transparently
        # to the previous single-method behaviour when only one kind is present.
        full_volume_map = self.volume_map
        nbdcopy_entries = self._entries_by_method("nbdcopy")
        convhost_entries = self._entries_by_method("qemu")

        self.log.info(
            "Transferring %d disk(s) via nbdcopy (nbdkit direct) and %d disk(s) "
            "via the conversion host (qemu-img convert).",
            len(nbdcopy_entries),
            len(convhost_entries),
        )

        forwarding_started = False
        try:
            # 1. Prepare source-side NBD URLs for each transfer method.
            if nbdcopy_entries:
                self.volume_map = nbdcopy_entries
                migration_params = self.ser_server.migration_params()
                nbdkit_disks = migration_params.get("nbdkit_disks")
                if nbdkit_disks:
                    self.log.info("Multi-disk nbdkit mode: %d disks", len(nbdkit_disks))
                    self._setup_nbdkit_disks_urls(nbdkit_disks)
                else:
                    self.log.info("Single-disk nbdkit mode (legacy)")
                    self._setup_nbdkit_direct_urls(
                        self.nbdkit_socket_uri, self.nbdkit_export_name
                    )
                self.volume_map = full_volume_map

            if convhost_entries:
                self.log.info("Using SSH forwarding mode with qemu-img convert")
                self.volume_map = convhost_entries
                self._create_forwarding_process()
                forwarding_started = True
                self.volume_map = full_volume_map

            # 2. Create and attach the destination volumes for every disk.
            self._create_destination_volumes()
            self._attach_destination_volumes()

            # 3. Copy the data using the right tool per disk.
            if nbdcopy_entries:
                self.volume_map = nbdcopy_entries
                self._convert_destination_volumes_nbdcopy()
                self.volume_map = full_volume_map
            if convhost_entries:
                self.volume_map = convhost_entries
                self._convert_destination_volumes()
                self.volume_map = full_volume_map

            # 4. Detach all destination volumes from the conversion host.
            self._detach_destination_volumes()
        finally:
            # Always restore the full map so the caller builds the block device
            # mapping from every disk, then tear down any SSH forwarding.
            self.volume_map = full_volume_map
            if forwarding_started:
                self._stop_forwarding_process()
                self._release_ports()


def build_block_device_mapping(volume_map, boot_volume_delete_on_termination=True):
    """Build a block_device_mapping_v2 structure from a destination `volume_map`.

    The volume copied from `/dev/vda` is the boot volume, every other
    volume is attached as a data volume. Data volumes are always
    preserved when the server is destroyed, the boot volume follows
    the workload's `boot_volume_delete_on_termination` migration param.

    Returns: list of dicts for OpenStack's create_server()
    """
    block_device_mapping = []
    for path in sorted(volume_map.keys()):
        name = path.split("/")[-1]
        uuid = volume_map[path]["dest_id"]

        if path == "/dev/vda":
            entry = {
                "boot_index": 0,
                "delete_on_termination": boot_volume_delete_on_termination,
                "destination_type": "volume",
                "device_name": name,
                "source_type": "volume",
                "uuid": uuid,
            }
        else:
            entry = {
                "boot_index": -1,
                "delete_on_termination": False,
                "destination_type": "volume",
                "device_name": name,
                "source_type": "volume",
                "uuid": uuid,
            }
        block_device_mapping.append(entry)

    return block_device_mapping


def run_module():
    argument_spec = os_auth.openstack_full_argument_spec(
        data=dict(type="dict", required=True),
        conversion_host=dict(type="dict", required=True),
        ssh_key_path=dict(type="str", required=True, no_log=True),
        ssh_user=dict(type="str", required=True),
        transfer_uuid=dict(type="str", required=True),
        src_conversion_host_address=dict(type="str", required=True),
        volume_map=dict(type="dict", required=True),
        dst_conversion_host_address=dict(type="str", default=None),
        state_file=dict(type="str", default=None),
        log_file=dict(type="str", default=None),
        timeout=dict(type="int", default=DEFAULT_TIMEOUT),
        use_nbdkit_direct=dict(type="bool", default=False),
        nbdkit_socket_uri=dict(type="str", default=None),
        nbdkit_export_name=dict(type="str", default=None),
        nbdcopy_connections=dict(type="int", default=None),
        nbdcopy_requests=dict(type="int", default=None),
        nbdcopy_request_size=dict(type="int", default=None),
    )

    result = dict(
        changed=False,
    )

    module = AnsibleModule(
        argument_spec=argument_spec,
    )

    conn = os_auth.get_connection(module)
    ser_server = server.Server.from_data(module.params["data"])
    params, info = ser_server.params_and_info()

    # Required parameters
    destination_conversion_host_id = module.params["conversion_host"]["id"]
    ssh_key_path = module.params["ssh_key_path"]
    ssh_user = module.params["ssh_user"]
    transfer_uuid = module.params["transfer_uuid"]
    source_conversion_host_address = module.params["src_conversion_host_address"]
    volume_map = module.params["volume_map"]

    # Optional parameters
    destination_conversion_host_address = module.params.get(
        "dst_conversion_host_address", None
    )
    state_file = module.params.get("state_file", None)
    log_file = module.params.get("log_file", None)
    timeout = module.params["timeout"]

    # NBDkit direct socket mode parameters
    migration_params = ser_server.migration_params()
    use_nbdkit_direct = module.params.get("use_nbdkit_direct", False) or migration_params.get("use_nbdkit_direct", False)
    nbdkit_socket_uri = module.params.get("nbdkit_socket_uri") or migration_params.get("nbdkit_socket_uri")
    nbdkit_export_name = module.params.get("nbdkit_export_name") or migration_params.get("nbdkit_export_name")
    nbdkit_disks = migration_params.get("nbdkit_disks")

    # Validate nbdkit parameters
    # Either nbdkit_disks (multi-disk mode) or nbdkit_socket_uri (legacy single-disk) is required
    if use_nbdkit_direct and not nbdkit_disks and not nbdkit_socket_uri:
        module.fail_json(msg="nbdkit_disks or nbdkit_socket_uri is required when use_nbdkit_direct is true")

    destination_host = OpenStackDestinationVolume(
        conn,
        destination_conversion_host_id,
        ssh_key_path,
        ssh_user,
        transfer_uuid,
        source_conversion_host_address,
        volume_map,
        ser_server,
        destination_conversion_host_address=destination_conversion_host_address,
        state_file=state_file,
        log_file=log_file,
        timeout=timeout,
        use_nbdkit_direct=use_nbdkit_direct,
        nbdkit_socket_uri=nbdkit_socket_uri,
        nbdkit_export_name=nbdkit_export_name,
        nbdcopy_connections=module.params.get("nbdcopy_connections"),
        nbdcopy_requests=module.params.get("nbdcopy_requests"),
        nbdcopy_request_size=module.params.get("nbdcopy_request_size"),
    )
    destination_host.transfer_exports()

    result["volume_map"] = destination_host.volume_map
    result["block_device_mapping"] = build_block_device_mapping(
        destination_host.volume_map,
        boot_volume_delete_on_termination=migration_params.get(
            "boot_volume_delete_on_termination", True
        ),
    )

    module.exit_json(**result)


def main():
    run_module()


if __name__ == "__main__":
    main()
