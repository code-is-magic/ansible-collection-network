# Cloudflare Access service tokens

Run on a single trusted localhost with Python 3.11+, 1Password CLI 2 on PATH and
an existing OP_SERVICE_ACCOUNT_TOKEN in the controller environment. Use a dedicated
vault where the service account can list, read, create and edit the required items.
The Cloudflare management credential must allow Access service token reads and writes
in that account. This role does not grant application access, update consumers, create
management API tokens, renew lifetimes or delete anything.

## Ensure

Commit the non-secret variables in the private consumer. The account ID, API Credential
item ID and vault name are required inputs. Keep their values outside this collection.
The token spec is a dictionary. Use separate API Credential titles per client.

```yaml
cloudflare_access_service_token_spec:
  token_name: example-client
  id_item: example/client-id
  secret_item: example/client-secret
  duration: 8760h
```

```yaml
- hosts: localhost
  connection: local
  gather_facts: false
  vars_files:
    - vars/access-controller.yml
    - vars/example-client.yml
  roles:
    - richard_lynch.network.cloudflare_access_service_token
```

The controller file supplies `cloudflare_access_service_token_account_id`,
`cloudflare_access_service_token_api_item` (item ID, field `credential`) and
`cloudflare_access_service_token_vault`. The role reads the complete account listing
before creating. It writes the one-time secret before the recoverable ID. Both use
concealed `credential` fields. The helper passes item JSON over stdin and emits fixed
status text only. No provider credential is returned to Ansible.

**Ensure never rotates**, even with rotation variables in scope. Duration is a positive
whole number of hours used only for creation. Existing pairs are preserved and the
client ID is checked. Access does not return the stored secret. Verify actual service
access separately, including expiry, enabled state and the application's policy.

## Rotate separately

Use a separate manual play on the same controller with the same inputs. Commit this
request separately and include only the target spec. Never use extra variables for it.

```yaml
cloudflare_access_service_token_rotation:
  token_name: example-client
  request_id: 1
  grace_seconds: 3600
```

```yaml
- name: Rotate the selected service token
  ansible.builtin.include_role:
    name: richard_lynch.network.cloudflare_access_service_token
    tasks_from: rotate
```

Start at request 1 per token, then increment by one. Repeating the last request is
unchanged. Gaps, older requests, changed overlap at the same number and mismatched
names fail. Configure 0–86400 seconds of overlap. Use zero for immediate expiry.
Use check mode first for either action. It reads both providers and predicts changes.
Rotation preserves the object and client ID. Refresh consumers and prove access before
the old secret expires. Retire the request after verification. Reverting Git cannot
restore a revoked credential.

## Failure and recovery

Use one writer across all controllers. A local advisory lock serialises calls by one user.
A duplicate name or title, an incomplete listing or a mismatched ID stops the operation.
A legacy secret can rotate only if its existing notes identify that token.
The `cf-access-v1-` tag on the secret records its object ID, request number and overlap.
Preserve the tag. A creation interrupted after saving the secret can repair the missing ID
on the next ensure when the creation tag matches.

A provider timeout may have committed a write. Stop other writers and inspect the
provider audit trail and item history. A pending tag blocks automatic retries. Restore
the previous item version only after proving Cloudflare never rotated. If a one-time
secret was lost, recover through a separately approved provider operation, verify the
pair and reconcile the marker before resuming. Never delete and recreate blindly.

See the [Cloudflare API](https://developers.cloudflare.com/api/zero-trust/access/service-tokens/methods/rotate/)
and [1Password item CLI](https://developer.1password.com/docs/cli/reference/management-commands/item/).
