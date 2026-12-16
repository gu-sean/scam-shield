# /// script
# requires-python = ">=3.11"
# dependencies = ["oci>=2.130"]
# ///
"""Oracle 무료 VM을 자리가 날 때까지 몇 분마다 만들어 본다.

콘솔에서 'Out of capacity'가 계속 날 때 쓴다. 무료 한도 안의 모양만 만들며 유료 자원은 만들지 않는다.
    uv run deploy/oci_launch.py              # ARM 2/12GB → AMD 1GB → ARM 1/6GB → AMD 1GB … 차례로, 먼저 되는 것
    uv run deploy/oci_launch.py --arm-only   # ARM만 (사례 검색까지 쓰려면)
    uv run deploy/oci_launch.py --check      # 설정만 확인하고 만들지 않음
    uv run deploy/oci_launch.py --hours 2    # 2시간 해서 안 되면 멈춤

AMD 1GB(VM.Standard.E2.1.Micro)가 만들어지면 deploy/.env 에 SMALL_VM=1 을 써야 한다 (docs/deploy.md).

필요한 것
- ~/.oci/config 와 API 키 (콘솔 → 프로필 → API keys → Add API key 에서 받음)
- ~/.ssh/oracle-scam-shield.pub (VM에 넣을 SSH 공개 키)

하는 일
1. 공개 서브넷이 없으면 VCN, 인터넷 게이트웨이, 라우팅, 공개 서브넷을 만든다 (모두 무료 자원)
2. 기본 보안 목록에 80·443 포트를 연다 (22는 기본으로 열려 있음)
3. 'scam-shield' VM이 이미 있으면 아무것도 만들지 않는다
4. 자리 부족이면 기다렸다가 다시 시도하고, 만들어지면 공인 IP를 출력한다
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

import oci

NAME = "scam-shield"
ARM = "VM.Standard.A1.Flex"  # 무료 한도 4 OCPU / 24GB 안에서 크기를 고른다
MICRO = "VM.Standard.E2.1.Micro"  # 무료 AMD, 1 OCPU / 1GB 고정
# (모양, OCPU, 메모리GB). Oracle이 생성 요청을 약 7분에 한 번만 받아서(429) 한 번에 하나씩 차례로 시도한다
CANDIDATES = [(ARM, 2, 12), (MICRO, 1, 1), (ARM, 1, 6), (MICRO, 1, 1)]
SSH_PUB = Path.home() / ".ssh" / "oracle-scam-shield.pub"
OUT = Path(__file__).with_name("oracle-vm.txt")


def log(msg: str) -> None:
    print(f"[{datetime.now():%m-%d %H:%M:%S}] {msg}", flush=True)


def public_subnet(net: oci.core.VirtualNetworkClient, comp: str, create: bool) -> oci.core.models.Subnet | None:
    for s in net.list_subnets(comp).data:
        if s.lifecycle_state == "AVAILABLE" and not s.prohibit_public_ip_on_vnic:
            return s
    if not create:
        return None
    log("공개 서브넷이 없어 새로 만듭니다 (VCN, 인터넷 게이트웨이, 서브넷)")
    vcn = net.create_vcn(
        oci.core.models.CreateVcnDetails(compartment_id=comp, cidr_blocks=["10.0.0.0/16"], display_name=f"{NAME}-vcn")
    ).data
    vcn = oci.wait_until(net, net.get_vcn(vcn.id), "lifecycle_state", "AVAILABLE").data
    igw = net.create_internet_gateway(
        oci.core.models.CreateInternetGatewayDetails(
            compartment_id=comp, vcn_id=vcn.id, is_enabled=True, display_name=f"{NAME}-igw"
        )
    ).data
    oci.wait_until(net, net.get_internet_gateway(igw.id), "lifecycle_state", "AVAILABLE")
    net.update_route_table(
        vcn.default_route_table_id,
        oci.core.models.UpdateRouteTableDetails(
            route_rules=[oci.core.models.RouteRule(destination="0.0.0.0/0", network_entity_id=igw.id)]
        ),
    )
    subnet = net.create_subnet(
        oci.core.models.CreateSubnetDetails(
            compartment_id=comp,
            vcn_id=vcn.id,
            cidr_block="10.0.0.0/24",
            display_name=f"{NAME}-subnet",
            prohibit_public_ip_on_vnic=False,
        )
    ).data
    return oci.wait_until(net, net.get_subnet(subnet.id), "lifecycle_state", "AVAILABLE").data


def open_web_ports(net: oci.core.VirtualNetworkClient, subnet: oci.core.models.Subnet) -> None:
    for sl_id in subnet.security_list_ids:
        sl = net.get_security_list(sl_id).data
        rules = list(sl.ingress_security_rules)
        have = {
            r.tcp_options.destination_port_range.min
            for r in rules
            if r.protocol == "6" and r.source == "0.0.0.0/0" and r.tcp_options and r.tcp_options.destination_port_range
        }
        missing = [p for p in (80, 443) if p not in have]
        if not missing:
            continue
        for p in missing:
            rules.append(
                oci.core.models.IngressSecurityRule(
                    protocol="6",
                    source="0.0.0.0/0",
                    tcp_options=oci.core.models.TcpOptions(
                        destination_port_range=oci.core.models.PortRange(min=p, max=p)
                    ),
                    description="scam-shield HTTPS(Caddy)",
                )
            )
        net.update_security_list(sl_id, oci.core.models.UpdateSecurityListDetails(ingress_security_rules=rules))
        log(f"보안 목록 '{sl.display_name}'에 포트 {missing}를 열었습니다")


def ubuntu_image(compute: oci.core.ComputeClient, comp: str, shape: str) -> oci.core.models.Image:
    images = compute.list_images(
        comp,
        operating_system="Canonical Ubuntu",
        operating_system_version="24.04",
        shape=shape,
        sort_by="TIMECREATED",
        sort_order="DESC",
    ).data
    images = [i for i in images if "Minimal" not in i.display_name]
    if not images:
        sys.exit(f"{shape}에 맞는 Ubuntu 24.04 이미지를 찾지 못했습니다")
    return images[0]


def existing(compute: oci.core.ComputeClient, comp: str) -> oci.core.models.Instance | None:
    for i in compute.list_instances(comp, display_name=NAME).data:
        if i.lifecycle_state not in ("TERMINATED", "TERMINATING"):
            return i
    return None


def public_ip(compute: oci.core.ComputeClient, net: oci.core.VirtualNetworkClient, comp: str, inst_id: str) -> str:
    for att in compute.list_vnic_attachments(comp, instance_id=inst_id).data:
        if att.lifecycle_state == "ATTACHED":
            return net.get_vnic(att.vnic_id).data.public_ip or "(없음)"
    return "(없음)"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="설정만 확인하고 VM은 만들지 않음")
    ap.add_argument("--arm-only", action="store_true", help="ARM만 시도 (AMD 1GB는 만들지 않음)")
    ap.add_argument("--wait", type=int, default=400, help="다음 시도까지 초 (기본 400, Oracle이 약 7분에 한 번만 받음)")
    ap.add_argument("--hours", type=float, default=0, help="이 시간이 지나도 안 되면 멈춤 (기본 0 = 될 때까지)")
    args = ap.parse_args()
    candidates = [c for c in CANDIDATES if c[0] == ARM] if args.arm_only else CANDIDATES

    config = oci.config.from_file()
    oci.config.validate_config(config)
    comp = config["tenancy"]
    identity = oci.identity.IdentityClient(config)
    compute = oci.core.ComputeClient(config)
    net = oci.core.VirtualNetworkClient(config)

    ad = identity.list_availability_domains(comp).data[0].name
    log(f"지역 {config['region']}, 가용 영역 {ad}")
    if not SSH_PUB.exists():
        sys.exit(f"SSH 공개 키가 없습니다: {SSH_PUB}")

    inst = existing(compute, comp)
    if inst:
        log(
            f"'{NAME}' VM이 이미 있습니다 ({inst.shape}, {inst.lifecycle_state}). 공인 IP: {public_ip(compute, net, comp, inst.id)}"
        )
        return

    images = {shape: ubuntu_image(compute, comp, shape) for shape in {c[0] for c in candidates}}
    for shape, image in images.items():
        log(f"이미지 ({shape}): {image.display_name}")
    subnet = public_subnet(net, comp, create=not args.check)
    if args.check:
        log(f"공개 서브넷: {subnet.display_name if subnet else '없음 (실행하면 만듭니다)'}")
        log("설정 확인 끝 (--check 라서 VM은 만들지 않았습니다)")
        return
    log(f"공개 서브넷: {subnet.display_name}")
    open_web_ports(net, subnet)

    attempt = 0
    deadline = time.monotonic() + args.hours * 3600 if args.hours > 0 else None
    while True:
        if deadline and time.monotonic() >= deadline:
            log(f"{args.hours:g}시간 동안 자리가 나지 않아 멈춥니다 ({attempt}번 시도)")
            return
        shape, ocpus, mem = candidates[attempt % len(candidates)]
        attempt += 1
        details = oci.core.models.LaunchInstanceDetails(
            display_name=NAME,
            compartment_id=comp,
            availability_domain=ad,
            shape=shape,
            # Micro는 크기가 정해져 있어 shape_config를 주지 않는다
            shape_config=None
            if shape == MICRO
            else oci.core.models.LaunchInstanceShapeConfigDetails(ocpus=ocpus, memory_in_gbs=mem),
            source_details=oci.core.models.InstanceSourceViaImageDetails(image_id=images[shape].id),
            create_vnic_details=oci.core.models.CreateVnicDetails(subnet_id=subnet.id, assign_public_ip=True),
            metadata={"ssh_authorized_keys": SSH_PUB.read_text().strip()},
        )
        label = f"{shape} {ocpus} OCPU/{mem}GB"
        try:
            inst = compute.launch_instance(details).data
        except oci.exceptions.ServiceError as e:
            msg = (e.message or "").lower()
            if "capacity" in msg:
                log(f"{attempt}번째 시도 ({label}): 자리 부족")
            elif e.status == 429:
                attempt -= 1  # 이번 것은 시도하지 못했으니 다음에 다시
                log("요청이 너무 잦다고 해서 쉽니다")
            elif "limit" in msg:
                sys.exit(f"무료 한도 초과로 거절됐습니다 (이미 만든 VM이 있는지 콘솔에서 확인): {e.message}")
            else:
                raise
            time.sleep(args.wait)
            continue
        log(f"만들기 시작됨 ({label}). 켜질 때까지 기다립니다")
        oci.wait_until(compute, compute.get_instance(inst.id), "lifecycle_state", "RUNNING", max_wait_seconds=900)
        ip = public_ip(compute, net, comp, inst.id)
        small = "\n# 메모리 1GB: deploy/.env 에 SMALL_VM=1\n" if shape == MICRO else "\n"
        OUT.write_text(f"name={NAME}\nshape={label}\npublic_ip={ip}\nssh_key=~/.ssh/oracle-scam-shield{small}")
        log(f"완료! {label}, 공인 IP: {ip}  (deploy/oracle-vm.txt 에도 적었습니다)")
        return


if __name__ == "__main__":
    main()
