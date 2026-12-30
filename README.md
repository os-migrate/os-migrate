# OpenStack to Openstack migration tooling
OS Migrate is an open source toolbox for parallel cloud migration
between OpenStack clouds.

[![consistency-functional](https://github.com/os-migrate/os-migrate/actions/workflows/consistency-functional.yml/badge.svg?branch=main)](https://github.com/os-migrate/os-migrate/actions/workflows/consistency-functional.yml)
[![container-image-build](https://github.com/os-migrate/os-migrate/actions/workflows/container-image-build.yml/badge.svg?branch=main)](https://github.com/os-migrate/os-migrate/actions/workflows/container-image-build.yml)
[![docs-build](https://github.com/os-migrate/os-migrate/actions/workflows/docs-build.yml/badge.svg?branch=main)](https://github.com/os-migrate/os-migrate/actions/workflows/docs-build.yml)
<img src="https://img.shields.io/badge/Python-v3.10+-blue.svg">
<img src="https://img.shields.io/badge/Ansible-v2.16+-blue.svg">
<a href="https://opensource.org/licenses/Apache-2.0">
  <img src="https://img.shields.io/badge/License-Apache2.0-blue.svg">
</a>

## Description

Parallel cloud migration modernizes an OpenStack deployment.
It does not upgrade the original cluster in place.
Instead, it deploys a second OpenStack cluster next to the original.
It migrates tenant content from the original cluster to the new cluster.
As hardware resources free up in the original cluster, you can add them to the new cluster.

OS Migrate provides a framework for exporting and importing resources between two clouds.
It is a collection of Ansible playbooks that cover basic functionality.
The collection does not guarantee a fit for every use case out of the box.
You can craft custom playbooks with the OS Migrate collection pieces (roles and modules) as building blocks.

OS Migrate uses only the official OpenStack API.
OS Migrate does not use direct database access or other methods to export or import data. The Ansible playbooks contained in OS Migrate are idempotent. If
a command fails, you can retry with the same command.


## Requirements

- **Ansible**: 2.16.0 or higher
- **Python**: 3.10 or higher
- **Python Dependencies**: See `requirements.txt` for runtime dependencies including:
  - openstacksdk >= 4.21.0
  - python-openstackclient >= 7.0
  - passlib >= 1.7.4
  - PyYAML >= 6.0.2
  - jmespath >= 1.0.0 (required by the `os_migrate.os_migrate.json_query` filter)
- **Binary Dependencies**: See `bindep.txt` for system package requirements


## Installation

### For Red Hat Customers (Recommended)

This collection is available through Red Hat Automation Hub as certified content for Ansible Automation Platform subscribers. To install from Automation Hub:

1. Configure your `ansible.cfg` to use Automation Hub:
   ```ini
   [galaxy]
   server_list = automation_hub

   [galaxy_server.automation_hub]
   url=https://console.redhat.com/api/automation-hub/content/published/
   token=<your_token_here>
   ```

2. Install the collection:
   ```bash
   ansible-galaxy collection install os_migrate.os_migrate
   ```

You can also include it in a `requirements.yml` file:
```yaml
collections:
  - name: os_migrate.os_migrate
```

Then install with:
```bash
ansible-galaxy collection install -r requirements.yml
```

### For Community Users

Community users can install from Ansible Galaxy:

```bash
ansible-galaxy collection install os_migrate.os_migrate
```

To upgrade to the latest version:
```bash
ansible-galaxy collection install os_migrate.os_migrate --upgrade
```

To install a specific version:
```bash
ansible-galaxy collection install os_migrate.os_migrate:==1.0.0
```

See [using Ansible collections](https://docs.ansible.com/ansible/devel/user_guide/collections_using.html) for more details.

### Post-Installation Setup

After installation, ensure you have:
- Valid OpenStack credentials for both source and destination environments
- Network connectivity between your Ansible control node and OpenStack API endpoints
- Sufficient permissions to create and manage OpenStack resources in both environments

## Overview

With OS Migrate, you can test a migration from one existing OpenStack deployment to another.
You can also migrate one project to another in a single deployment.
These docs cover the migration of one project to another within a single deployment.

The concepts and prerequisites are the same for other deployments.

### Prerequisites for Migration

- Source environment credentials
- Destination environment credentials
- Existing images in both source and destination environments
- Flavors
- Public network
- Space requirements
    - 2 images totalling 1.25 GB
    - 1 volume totalling 1 GB in source environment
    - 2 volumes totalling 6 GB in destination environment
    - 2 VMs totalling 35 GB disk usage in each environment


## Workflow

You need these steps to meet the requirements above.
You need these steps to run an end-to-end migration in a test environment.
The migration moves resources from one project to another.

A typical ordered network+compute migration:
```bash
# export step
export_networks  → export_subnets → export_routers → export_security_groups
export_security_group_rules → export_flavors → export_keypairs → export_workloads
# import step
import_networks  → import_subnets → import_routers → import_security_groups
import_security_group_rules → import_flavors → import_keypairs → import_workloads
```

### Create source environment and destination environment projects and users
```yaml
# Create the src user in the default domain with password 'redhat'
openstack user create --domain default --password redhat src

# Create the src project
openstack project create --domain default src

# Assign src user a 'member' role in the src project
openstack role add \
--user src --user-domain default \
--project src --project-domain default member

# Confirm role assignment was successful
openstack role assignment list --project src

# Create the dst user in the default domain with password 'redhat'
openstack user create --domain default --password redhat dst

# Create the dst project
openstack project create --domain default dst

# Assign dst user a 'member' role in the src project
openstack role add \
--user dst --user-domain default \
--project dst --project-domain default member

# Confirm role assignment was successful
openstack role assignment list --project dst
```


### Create images
```yaml
# Download images
wget https://cloud.centos.org/centos/9-stream/x86_64/images/CentOS-Stream-GenericCloud-9-20230704.1.x86_64.qcow2
wget http://download.cirros-cloud.net/0.4.0/cirros-0.4.0-x86_64-disk.img

# Create images in glance from these downloads
openstack image create --public --disk-format qcow2 --file \
    CentOS-Stream-GenericCloud-9-20230704.1.x86_64.qcow2 CentOS-Stream-GenericCloud-9-20230704.1.x86_64.qcow2
openstack image create --public --disk-format raw --file cirros-0.4.0-x86_64-disk.img cirros-0.4.0-x86_64-disk.img
```


### Create flavors
```yaml
openstack flavor create --public \
--ram 256 --disk 5 --vcpus 1 --rxtx-factor 1 m1.xtiny

openstack flavor create --public \
--ram 2048 --disk 30 --vcpus 2 --rxtx-factor 1 m1.large
```


### Create public network
If your OpenStack environment does not have a public network yet, create one.
The parameters below work in most cases if you deploy your OpenStack environment with the Infrared Virsh plugin.
If you deployed with another method, adjust the parameters.

```yaml
openstack network create \
     --mtu 1500 \
     --external \
     --provider-network-type flat \
     --provider-physical-network datacentre \
     public

openstack subnet create \
    --network public \
    --gateway 10.0.0.1 \
    --subnet-range 10.0.0.0/24 \
    --allocation-pool start=10.0.0.150,end=10.0.0.190 \
    public
```


## Running a migration
Copy the above config to file custom-config.yaml in the local directory of your local os-migrate source.

```yaml
os_migrate_src_auth:
  auth_url: http://10.0.0.131:5000/v3
  password: redhat
  project_domain_name: Default
  project_name: src
  user_domain_name: Default
  username: src
os_migrate_src_region_name: regionOne
os_migrate_dst_auth:
  auth_url: http://10.0.0.131:5000/v3
  password: redhat
  project_domain_name: Default
  project_name: dst
  user_domain_name: Default
  username: dst
os_migrate_dst_region_name: regionOne

os_migrate_data_dir: /root/os_migrate/local/migrate-data

os_migrate_conversion_host_ssh_user: cloud-user
os_migrate_src_conversion_external_network_name: nova
os_migrate_dst_conversion_external_network_name: nova
os_migrate_conversion_flavor_name: m1.large
os_migrate_conversion_image_name: CentOS-Stream-GenericCloud-8-20220913.0.x86_64.qcow2

os_migrate_src_osm_server_flavor: m1.xtiny
os_migrate_src_osm_server_image: cirros-0.4.0-x86_64-disk.img
os_migrate_src_osm_router_external_network: nova

os_migrate_src_validate_certs: False
os_migrate_dst_validate_certs: False

os_migrate_src_release: 16
os_migrate_dst_release: 16

os_migrate_src_conversion_net_mtu: 1400
os_migrate_dst_conversion_net_mtu: 1400
```

Run the migration suite using the above steps.
```yaml
OS_MIGRATE_E2E_TEST_ARGS='-e @/root/os_migrate/local/custom-config.yaml' ./toolbox/run make test-e2e-tenant
```


## Contributing
As an open source project, OS Migrate welcomes contributions from the community at large.
The following guide provides information on how to add a new role to the project and where to add additional testing or documentation artifacts.
This guide is not an exhaustive reference.
It is a living document subject to change as needed when the project formalizes any practice or pattern.
See the [OS Migrate developer documentation](https://os-migrate.github.io/os-migrate/devel/README.html).


## Support

The Red Hat OpenStack Migration team maintains this collection.

### Customer Support

This collection is Red Hat Ansible Certified Content.
That status entitles this collection to support through the Ansible Automation Platform (AAP).
Use the **Create issue** button at the top right corner of the [Automation Hub](https://console.redhat.com/ansible/automation-hub/).

### Community Support

Use the list below when both of these conditions are true.
You cannot open a support case with Red Hat.
Galaxy or GitHub is the source of your collection.

- **GitHub Issues**: Open a bug report or feature request at [https://github.com/os-migrate/os-migrate/issues](https://github.com/os-migrate/os-migrate/issues)
- **Ansible Forum**: Request community help at [https://forum.ansible.com/](https://forum.ansible.com/)


## Release Notes and Roadmap

### Red Hat Customers

For Red Hat customers using this collection through Ansible Automation Hub, release information and distributions are available at:
[https://console.redhat.com/ansible/automation-hub/repo/published/os_migrate/os_migrate/distributions/](https://console.redhat.com/ansible/automation-hub/repo/published/os_migrate/os_migrate/distributions/)

### Community Users

For community users who obtained this collection from Galaxy or GitHub, changelog information is available at:
[https://github.com/os-migrate/os-migrate/blob/main/CHANGELOG.rst](https://github.com/os-migrate/os-migrate/blob/main/CHANGELOG.rst)

## Related Information

- For detailed guides, prerequisites, and troubleshooting, please see the [OS Migrate Documentation](https://os-migrate.github.io/documentation/).
- Optional tags and variables to run a migration [end-to-end](https://os-migrate.github.io/os-migrate/devel/dev-env-setup.html#optional-tags-to-pass-to-e2e-tests).
- A [demo of os-migrate](https://www.youtube.com/watch?v=1AQKTcZi85A) and the webinar on streamlining [VM Migrations](https://www.redhat.com/en/events/webinar/stream-os-migrate) on Red Hat OpenStack.

## License Information

[Apache License, Version 2.0](https://www.apache.org/licenses/LICENSE-2.0.txt)
