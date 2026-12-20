"""First-install demand shared by the wizard, the field quote and the receipt."""
from delivery import require


def footprint(zones, replicas, master_size, install_size, mirror_data, jump, disk, nas):
    # Worker template and ROS mirror/jump system disks are independent of masters.
    require(1 <= zones <= 3 and replicas > 0)
    distribution = [replicas + int(i == 0) for i in range(zones)]
    base = 3 * (master_size + install_size) + 40 + mirror_data + 20 * int(jump) + zones * replicas * 40
    claims = 60 * int(disk)
    return dict(workers=distribution, ecs=4 + int(jump) + sum(distribution),
                base=base, scale=40, claims=claims, diskGiB=base + max(40, claims),
                nasGiB=20 * int(disk and nas), lb=2, snapshot=1 + int(disk))
