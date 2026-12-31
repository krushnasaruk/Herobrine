# TakrarSetu — Roles, Hierarchy and Complaint Resolution

## 1. Purpose

TakrarSetu connects citizens with the local government authority responsible for resolving their civic problems. A complaint should reach the correct office directly, have a clearly responsible person and deadline, and remain accountable until the problem is genuinely addressed.

This document describes only the roles, responsibilities, organizational hierarchy and complaint journey shown in the reference presentation.

## 2. The six roles

| Role | Primary responsibility | Area of responsibility |
| --- | --- | --- |
| Citizen | Reports a problem, follows its progress and confirms whether it has been fixed. | Their own complaints and reported problems. |
| Local Officer | Investigates assigned complaints and carries out or coordinates the required work. | Complaints assigned to them by the responsible office. |
| Local Supervisor | Oversees local officers and handles the first level of escalation. | Officers and complaints under their local supervision. |
| Authority Head | Leads one rural or urban authority and handles the next level of escalation. | Their respective rural or urban authority. |
| Collector | Oversees the entire district, monitors complaints across authorities and can sign off sensitive cases. | District-wide oversight. Does not directly change individual cases. |
| System Admin | Manages the platform's settings and administrative operations. | Stands outside the complaint-resolution chain and does not decide whether a problem is fixed. |

## 3. Organizational hierarchy

The administrative reporting hierarchy is:

```mermaid
flowchart TD
    C[Collector: district oversight] --> H[Authority Head: rural or urban authority]
    H --> S[Local Supervisor: oversees officers]
    S --> O[Local Officer: assigned work]
```

- The **Citizen** is the person who initiates the complaint and follows the outcome, not an administrative officer.
- The **System Admin** is outside this reporting hierarchy.
- The Authority Head is responsible for a particular rural or urban authority, not necessarily an entire department across the district.
- A complaint does not have to pass through every higher authority before work can begin. It is sent directly to the responsible office.

## 4. How a complaint travels

### Stage 1 — Citizen reports a problem

The citizen describes the issue, identifies where it is happening and provides any relevant supporting information. The citizen can review the complaint, correct it and confirm submission. Once confirmed, they receive a complaint reference number and can follow its progress.

### Stage 2 — Identify the responsible office

The complaint's category and location determine which office should handle it.

- The category identifies the type of work required, such as road repair or water supply.
- The location identifies the relevant village, ward or taluka.
- The applicable rules determine the responsible department and service deadline.
- The complaint reaches the rural or urban office responsible for that area.

### Stage 3 — Assign a Local Officer

Staff in the responsible office assign the complaint to an appropriate Local Officer. The officer becomes accountable for investigating the problem and carrying out or coordinating the work.

The case should show who is currently responsible and the date by which the work is expected to be completed.

### Stage 4 — Investigate and address the complaint

The Local Officer examines the reported problem, determines what work is necessary, coordinates the repair or corrective action and records progress in the case history. The Local Supervisor oversees officers and intervenes when necessary.

### Stage 5 — Review the outcome

Once the work has been performed, the officer reports the outcome. Sensitive or uncertain cases require human review; the Collector can provide sign-off where applicable for sensitive cases, without directly changing the complaint.

### Stage 6 — Citizen confirms the fix

The citizen is able to follow the case and confirm whether the reported problem has actually been fixed. An officer reporting completion should not be confused with the citizen confirming that the issue is resolved. If the problem remains, it must not be represented as a confirmed fix.

The intended outcome is a genuinely resolved complaint, not simply a closed record.

## 5. Escalation when work is delayed

Escalation is an exception to the normal resolution path. It occurs when the responsible level misses its deadline.

```mermaid
flowchart TD
    O[Local Officer] -->|First missed deadline| S[Local Supervisor]
    S -->|Second missed deadline| H[Authority Head]
    H -->|Third missed deadline| Q[Human-help queue]
```

| Situation | Next responsibility |
| --- | --- |
| Complaint has been assigned and is progressing on time | Local Officer continues the work. |
| First missed deadline | Local Supervisor handles the escalation. |
| Second missed deadline | Authority Head handles the escalation. |
| Third missed deadline | Complaint enters the human-help queue for intervention. |

The human-help queue is a destination for unresolved escalations, not a seventh user role. The presentation does not specify which individual must take every case from that queue.

The Collector can monitor cases across the district, including overdue or escalated cases, but the presentation does not make the Collector the automatic next case owner after the Authority Head. The Collector's role is district oversight and applicable sensitive-case sign-off.

Escalation preserves the original complaint reference, submission date and history. The citizen should not need to submit the same complaint again just because it has moved to a higher level.

## 6. Example: damaged road in Nanded

1. A citizen reports a damaged road and provides its location.
2. The complaint is identified as a road-related problem and given the applicable service deadline.
3. The location determines the responsible rural or urban road office.
4. Staff assign the complaint to a Local Officer.
5. The officer investigates the damage and coordinates the repair.
6. If the repair is completed, the officer records the outcome and the citizen can confirm whether the road is fixed.
7. If the first deadline is missed, the Local Supervisor takes up the escalation.
8. If the second deadline is missed, responsibility moves to the Authority Head.
9. If the third deadline is missed, the case enters the human-help queue for intervention.

## 7. Boundaries of responsibility

- A citizen reports and follows problems; they do not assign work to officers.
- A Local Officer performs assigned work; higher-level officials do not need to approve every routine step merely because they are higher in the hierarchy.
- A Local Supervisor oversees officers and handles local escalations.
- An Authority Head is accountable for the relevant rural or urban authority.
- A Collector provides district-wide oversight and applicable sensitive-case sign-off without directly changing cases.
- A System Admin does not determine whether the civic problem has been fixed.
- Role and geographical responsibility both determine who may view or change a case.
- The complaint retains its history and original submission date throughout its journey.

## 8. Reference and scope

Based on the supplied TakrarSetu presentation, especially slides **Roles (08/14)**, **Routing and escalation (09/14)**, and the citizen confirmation journey in **Chat and phone intake (05/14)**. The review requirement for sensitive or uncertain cases is shown on **Six agents (06/14)**.

The presentation does not define the exact final closing authority for every ordinary complaint, the detailed procedure following a citizen's disagreement with a repair, or the specific officer assigned to the human-help queue. Those decisions are intentionally left unspecified rather than inferred from job titles.
