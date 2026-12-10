# StackRox community contributions

Welcome to the StackRox contributions repository. This repository stores a variety of configuration files, scripts, and samples related to the deployment and use of the [StackRox Kubernetes security platform](https://www.stackrox.io) and [Red Hat Advanced Cluster Security](https://www.redhat.com/en/technologies/cloud-computing/openshift/advanced-cluster-security-kubernetes).

All code in this repo is provided as-is without warranty or support from Red Hat.

Join the #stackrox channel on [CNCF Slack](https://cncf.slack.com/) for community discussion and support.

We'd love your feedback! Please take care with any of the configurations in this repo before applying using these in your environment.

## What's in this Repository
* `ci/` samples for using StackRox *roxctl* command-line tool in CI/CD pipelines
* `ingress/`  configurations for StackRox under popular Kubernetes ingress controllers
* `completions/` shell auto-completions for roxctl
* `util-scripts/` scripts using Stackrox API or roxctl for popular tasks (export to csv,...)
  * `util-scripts/acs-webhook-receiver/` tutorial sample for ACS Generic Webhook alert receivers (NDJSON stream, reusable library, daily CSV example)
* `guides/` instructions on how to configure ACS or integrate it with 3rd party services
