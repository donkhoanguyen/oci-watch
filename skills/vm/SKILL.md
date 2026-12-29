---
name: vm
description: Show an Oracle Cloud VM's usage, history, storage, and billing status from the local oci-watch monitor. Use for /vm, $vm, or questions about this machine's utilization or OCI costs.
---

# Oracle VM

Run `"$HOME/.local/bin/oci-watch"` to refresh the snapshot. Use `--billing` for an explicit billing refresh or a request for current charges. Check `systemctl --user is-active oci-watch.timer` if the user asks about collection or history. Leave the timer, IAM, and host settings unchanged.

For a general check, show the refreshed dashboard inline when T3 rendering tools are available. Pass the absolute path of `~/.local/share/oci-watch/dashboard.html` to `html_preview`, then `html_render`. If the preview sandbox is blocked, try rendering directly at height 650. If rendering is unavailable, give a brief text summary of CPU, RAM, free disk, network traffic since boot, and billing status. Link the dashboard by absolute path. For a narrow question, focus on the requested metric.

If refresh fails, use `~/.local/share/oci-watch/status.txt` when available and label it as a cached snapshot with its UTC time. If no snapshot exists, report that the monitor is unavailable on this host.

Keep the answer short. Distinguish reported tenancy costs from the VM's hypothetical compute-only projection. When billing is unknown, say so and link [OCI Cost Analysis](https://cloud.oracle.com/account-management/cost-analysis). Never infer a zero bill or confirmed free-tier eligibility from that projection.
