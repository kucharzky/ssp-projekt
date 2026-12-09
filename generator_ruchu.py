import os
import time
import random
import threading
from mininet.topo import Topo
from mininet.net import Mininet
from mininet.node import RemoteController, OVSKernelSwitch
from mininet.link import TCLink
from mininet.cli import CLI
from mininet.log import setLogLevel


class SpineLeafTopo(Topo):

    def build(self):
        spines = [self.addSwitch('s{}'.format(i)) for i in range(1, 3)]
        leaves = [self.addSwitch('s{}'.format(i)) for i in range(3, 7)]

        host_id = 1
        for leaf in leaves:
            for _ in range(2):
                host = self.addHost('h{}'.format(host_id))
                self.addLink(leaf, host, bw=10, delay='1ms')
                host_id += 1

        for spine in spines:
            for leaf in leaves:
                self.addLink(spine, leaf, bw=20, delay='1ms')


def ensure_receivers(net, recv_procs, devnull):
    restarted = False
    for h in net.hosts:
        proc = recv_procs.get(h)
        if proc is None or proc.poll() is not None:
            recv_procs[h] = h.popen("ITGRecv", stdout=devnull, stderr=devnull)
            restarted = True
    if restarted:
        time.sleep(1.5)


def long_flows_worker(net, recv_procs, devnull, stop_event, target_flows=16):
    hosts = net.hosts
    long_procs = []
    port_offset = 0

    while not stop_event.is_set():
        ensure_receivers(net, recv_procs, devnull)
        long_procs = [p for p in long_procs if p.poll() is None]

        while len(long_procs) < target_flows and not stop_event.is_set():
            src, dst = random.sample(hosts, 2)
            proto = random.choice(['TCP', 'UDP'])
            duration = random.randint(120000, 300000)
            port = 10000 + (port_offset % 10000)
            port_offset += 1

            if proto == 'TCP':
                cmd = "ITGSend -T TCP -a {} -rp {} -u 128 1400 -E 80 -t {}".format(
                    dst.IP(), port, duration
                )
            else:
                cmd = "ITGSend -T UDP -a {} -rp {} -u 64 512 -E 40 -t {}".format(
                    dst.IP(), port, duration
                )

            long_procs.append(src.popen(cmd, stdout=devnull, stderr=devnull))
            stop_event.wait(0.2)

        stop_event.wait(2.0)

    for p in long_procs:
        if p.poll() is None:
            p.terminate()


def short_flows_worker(net, devnull, stop_event):
    hosts = net.hosts
    short_procs = []
    port_offset = 0

    while not stop_event.is_set():
        short_procs = [p for p in short_procs if p.poll() is None]

        src, dst = random.sample(hosts, 2)
        proto = random.choice(['TCP', 'UDP'])
        duration = random.randint(2000, 6000)
        rate = random.randint(30, 100)
        port = 20000 + (port_offset % 10000)
        port_offset += 1

        if proto == 'TCP':
            cmd = "ITGSend -T TCP -a {} -rp {} -u 128 1400 -E {} -t {}".format(
                dst.IP(), port, rate, duration
            )
        else:
            cmd = "ITGSend -T UDP -a {} -rp {} -u 64 512 -E {} -t {}".format(
                dst.IP(), port, rate, duration
            )

        short_procs.append(src.popen(cmd, stdout=devnull, stderr=devnull))
        stop_event.wait(random.uniform(1.0, 2.5))

    for p in short_procs:
        if p.poll() is None:
            p.terminate()


if __name__ == '__main__':
    setLogLevel('info')
    topo = SpineLeafTopo()
    net = Mininet(
        topo=topo,
        controller=None,
        switch=OVSKernelSwitch,
        link=TCLink,
        autoSetMacs=True
    )
    net.addController('c0', controller=RemoteController, ip='127.0.0.1', port=6653)

    net.start()
    time.sleep(5)
    net.pingAll()

    devnull = open(os.devnull, 'w')
    recv_procs = {}
    ensure_receivers(net, recv_procs, devnull)

    stop_event = threading.Event()
    elephant_thread = threading.Thread(
        target=long_flows_worker, args=(net, recv_procs, devnull, stop_event, 16)
    )
    mice_thread = threading.Thread(
        target=short_flows_worker, args=(net, devnull, stop_event)
    )

    elephant_thread.start()
    mice_thread.start()

    print("*** Ruch dziala w tle (odnawialne slonie + myszy). Wpisz 'exit' aby zakonczyc.")
    CLI(net)

    stop_event.set()
    elephant_thread.join()
    mice_thread.join()

    for p in recv_procs.values():
        if p.poll() is None:
            p.terminate()
    devnull.close()
    net.stop()
