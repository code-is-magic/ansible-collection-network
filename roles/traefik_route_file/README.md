# traefik_route_file

Owns one route file of a Traefik that already runs, whoever deployed it. Traefik must watch the
directory (`providers.file.watch: true`, as `service_traefik` sets it): the role never restarts it.

- It reads and writes the file you name and no other.
- A file that already means the same, whatever its comments, stays as it is.
- The previous file is kept beside the new one, as `<name>.<number>.<date>~`. Traefik does not load it.
- It then asks Traefik's API until every service of the file has the addresses you gave, and fails
  if that does not happen. The new file stays in place; run the role with the earlier content to go
  back. A change to a router or middleware alone is written but not waited for.
- With `--check --diff` it shows the difference and changes nothing.
- The difference is printed in full, so the content must hold no secret.

```yaml
- hosts: proxy
  tasks:
    - ansible.builtin.include_role:
        name: richard_lynch.network.traefik_route_file
      vars:
        traefik_route_file_name: app.yml
        traefik_route_file_api_url: https://traefik.example.com
        traefik_route_file_content:
          http:
            routers:
              app:
                entryPoints: [websecure]
                rule: Host(`app.example.com`)
                tls: {}
                service: app
            services:
              app:
                loadBalancer:
                  servers:
                    - url: http://app.internal.example.com:8080
```

Every option is in [meta/argument_specs.yml](meta/argument_specs.yml).

If another tool deploys the same file, the last one to run wins: take the file out of the other one.
