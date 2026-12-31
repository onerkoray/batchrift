# Offline dbt packages

BatchRift stages local dbt package resources in its disposable working directory. It never invokes dbt deps or installs project code during a check. Prepare and review dependencies before starting. The [dbt dependency documentation](https://docs.getdbt.com/reference/commands/deps) describes creating a lock file and installing packages.

## Registry example

In a reviewed project with the following packages.yml, prepare the locked dependencies with dbt deps in a controlled development environment. Ensure package-lock.yml and the installed dbt_utils directory are present.

```yaml
packages:
  - package: dbt-labs/dbt_utils
    version: 1.3.0
```

Run the following commands with your own case and checkout.

```sh
batchrift validate case.json --project analytics --json
batchrift plan case.json --project analytics
batchrift check case.json --project analytics --out report.json
```

BatchRift checks the manifest, locked versions, registry constraints, installed package identities and declared nested registry dependencies. The default installation directory is dbt_packages. A project can declare a different relative packages-install-path. Supply physical directories below the project root. A changed lock, changed project resources or changed staged package resources changes the project digest.

## Local package example

A reviewed macro package can live inside the project at vendor/helpers with its own dbt_project.yml and macros directory. Declare it once using either packages.yml or a package-only dependencies.yml.

```yaml
packages:
  - local: vendor/helpers
```

BatchRift reads the package directly from that directory and stages it under its declared project name. A purely local project requires no registry lock. If the local package declares registry dependencies, prepare the root lock and physical installations first.

## Content review

The packages array lists name, kind, locked_version and a SHA-256 digest over staged relative resource paths and bytes. The registry version is read from the lock. A package's internal project version may differ. A lock entry alone cannot establish the origin or authenticity of installed files. To reject modified resources, compare them against an independently reviewed copy and then add package_pins to your case. The map must cover every staged dependency and use lowercase digest strings. For the dbt_utils snapshot in this release the field is as follows.

```json
{"package_pins":{"dbt_utils":"346cdd9e9a22cf8d571f642c743f1a3f5c9d9b5be33cc1a3d078459e985c2220"}}
```

Use the digest from the specific reviewed checkout. Different line endings or resources change it. No dependency code is bundled in this distribution.

## Support boundary

Use one package manifest. Supported registry entries use static package identifiers and exact locked release versions with simple comparison constraints. Git, tarball, private hub resolution, project dependencies, nested local dependencies, Python models, symlinked resources, external paths and run hooks are outside this release. Use trusted projects only. SQL, macros and model-level hooks can have local or external effects. Offline staging does not block network access by project code.
