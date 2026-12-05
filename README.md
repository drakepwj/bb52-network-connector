# BB52 Network Connector

A serverless matchmaking backend for BB52, a multiplayer tactics game. Players create or join a match with a 4-digit code, then connect directly to the host. No game server runs, and gameplay traffic never passes through AWS.

**Stack:** AWS API Gateway (WebSocket), Lambda (Python), DynamoDB, Route 53, Terraform

**Status:** Deployed on AWS and tested in live multiplayer, with full matches played over the internet.

## How it works

```mermaid
sequenceDiagram
    participant H as Host
    participant C as Connector (AWS)
    participant J as Joiner
    H->>C: createMatch
    C->>H: matchCreated (4-digit code), hostSelected
    J->>C: joinMatch (code)
    C->>J: matchJoined, hostSelected
    H->>C: connectionInfo (LAN and public addresses)
    C->>J: connectionInfo
    J->>C: peerInfo (joiner's addresses)
    C->>H: peerInfo
    H<<->>J: Direct connection (NAT hole-punching)
```

## Design decisions

| Problem | Solution |
|---|---|
| Two matches could get the same 4-digit code | The server claims each code with a conditional DynamoDB write and retries on collision |
| Only the host knows its reachable addresses | The connector relays them without building or changing them |
| Strangers could run up the AWS bill | API Gateway rejects connections without a shared key, and a $5 budget sends alerts |
| Idle servers cost money | Everything is billed on demand |

## Limitations

- No TURN relay, so a host behind symmetric NAT must forward a UDP port.
- The shared key limits access but is not per-user authentication.
- No accounts or match history.

## Repository layout

| Path | Contents |
|---|---|
| `src/` | Lambda handlers and shared helpers |
| `terraform/` | Infrastructure modules |
| `docs/` | [Message protocol](docs/message-protocol.md), [API schema](docs/api-schema.md), [host selection](docs/host-selection.md) |
| `demo_client.py` | Two simulated players running a match setup end to end |
| `smoke_test.py` | Quick connection check |

## Deploy

Requires an AWS account, Terraform 1.10+, Python 3.12, `make`, `zip` and a Route 53 hosted zone. Set `root_domain` in `terraform/modules/dns/variables.tf` to your domain, and `subdomain` in `terraform/variables.tf` to the address you want under it.

```bash
make package
cd terraform
cp backend.hcl.example backend.hcl   # set your S3 state bucket
export TF_VAR_demo_key="<shared key>"
export TF_VAR_alarm_email="<alert email>"
terraform init -backend-config=backend.hcl
terraform apply
```

Then run the demo from the repo root:

```bash
pip install websockets
DEMO_KEY="<shared key>" python demo_client.py wss://<your-domain>
```

Remove everything with `terraform destroy` from the `terraform` folder.
