BB52 Network Connector
======================

The BB52 Network Connector is a lightweight, serverless backend that supports multiplayer session coordination for the BB52 tactics game. It handles match creation, player session tracking, host selection, and connection setup. The connector does NOT relay gameplay traffic or run the game simulation. Gameplay is hosted directly by one of the players’ game clients.

This repository contains all backend infrastructure, logic, and documentation. The Unity game client lives in a separate repository.

Purpose of This Repository
--------------------------

This repo exists to keep backend infrastructure isolated from the BB52 game client. It provides:

- Clean separation of concerns
- Independent versioning and CI/CD
- Secure handling of AWS credentials and Terraform state
- A standalone portfolio project demonstrating cloud architecture, IaC, and serverless design

Architecture Overview
---------------------

The BB52 Network Connector provides:

1. Matchmaking and Session Management
   - Create match sessions
   - Join existing matches
   - Track connected players
   - Store temporary session metadata

2. Host Selection
   - Determine which player will act as the match host
   - Notify all players of the selected host
   - Provide connection details needed for direct peer-to-host networking

3. WebSocket Signaling
   - Lightweight message relay for join/leave events, readiness, host selection, and connection info exchange
   - Only coordination messages, not gameplay traffic

4. Logging and Monitoring
   - CloudWatch logs for debugging
   - Metrics for connection attempts, failures, and match flow

5. Infrastructure-as-Code
   - All AWS resources deployed using Terraform
   - Reproducible, version-controlled, and easy to update or tear down

What This Service Does NOT Do
-----------------------------

To keep the architecture simple and low-cost, this backend does NOT:

- Host the game simulation
- Relay gameplay packets
- Run authoritative game logic
- Store persistent player accounts
- Perform NAT traversal (STUN/TURN)
- Act as a dedicated server

Gameplay is hosted by one of the players’ clients, chosen during match setup.

Repository Structure
--------------------

bb52-network-connector/
    terraform/
        modules/
            api_gateway/
            dynamodb/
            lambda/
            networking/
        main.tf
        variables.tf
        outputs.tf
        README.md

    src/
        lambda/
            matchmaking_handler.py
            websocket_connect.py
            websocket_disconnect.py
            websocket_message.py
        shared/
            utils.py

    docs/
        architecture-diagram.png
        message-protocol.md
        api-schema.md
        host-selection.md

    README.md

Explanation of Structure
------------------------

terraform/
    Contains all infrastructure-as-code. Each module represents a logical AWS component:
    - API Gateway WebSocket endpoint
    - Lambda functions
    - DynamoDB table
    - IAM roles
    - Networking resources

src/
    Contains the backend logic:
    - WebSocket connect/disconnect handlers
    - Message routing
    - Matchmaking logic
    - Host selection logic

docs/
    Contains human-readable documentation:
    - Architecture diagrams
    - Message protocol
    - API definitions
    - Host selection rules

Connection Flow Summary
-----------------------

1. Players connect to the AWS WebSocket endpoint.
2. One player creates a match.
3. Other players join the match.
4. AWS selects a host.
5. AWS distributes the host’s IP/port to all players.
6. Players disconnect from AWS.
7. Players connect directly to the host’s game client.
8. Gameplay happens peer-to-host.

AWS is only used for the setup phase, not gameplay.

Why This Architecture Works
---------------------------

- Extremely low cost (approximately $1–$5 per month)
- No dedicated servers required
- Minimal backend complexity
- Ideal for demos, play-testing, and early access
- Clean separation between game client and backend
- Strong portfolio value (Terraform, AWS, serverless, WebSockets)

Future Enhancements (Optional)
------------------------------

- TURN server for strict NAT environments
- Persistent player accounts
- Match history
- Dedicated server hosting
- Analytics events
- Rate limiting or throttling

These are intentionally out of scope for the initial demo.
