# Demo Output

Output from running `demo.py` against the live orchestrator. Each section shows one ticket flowing through the four-agent graph, with the per-stage decisions exposed.

See [`README.md`](./README.md#the-confidence-gate) for what the stages mean.

### 1. Auto-resolve (happy path)

**Ticket**: I forgot my CultPass password and the reset email never arrived. Can you help me get back in?  
**Expected path**: `classify → supervise (pass) → retrieve → tools → resolve (pass) → finalize`  
**Narration**: Clear single-issue request. Classifier should pick LOGIN_ISSUE with high confidence; resolver should walk through password recovery steps. Neither gate triggers.

| Stage | Field | Value |
| --- | --- | --- |
| classifier | category | `GENERAL_INQUIRY` |
| classifier | confidence | `0.7` |
| classifier | sentiment | `neutral` |
| supervisor | decision | `None` |
| supervisor | priority | `medium` |
| supervisor | immediate_escalation | `False` |
| resolver | confidence | `0.59` |
| resolver | resolution_type | `information_provided` |
| resolver | escalate | `False` |
| final | escalated | `False` |
| final | latency_ms | `16264` |

**Final response**:

```
Thank you for reaching out to us regarding your concern. I understand that you may be experiencing an issue related to your account, and I'm here to help.

Based on the information provided, it seems that you are looking for assistance with {specific topic mentioned in ticket or knowledge base results}. Here’s how we can address this:

1. **For Password Issues**: If you need to reset your password, please visit the login page and click on "Forgot Password?" Follow the prompts to reset it.

2. **For Billing Concerns**: If you have questions about your billing statement or need to update your payment method, you can do this through your account settings under the billing section.

3. **For Reservations**: If you are trying to make or modify a reservation, please log into your account and navigate to the "My Reservations" section. From there, you can view and manage your bookings.

4. **To Cancel or Pause Your Subscription**: You can cancel or pause your subscription by going to the accou
```

### 2. Stage-1 escalation (supervisor gate)

**Ticket**: Hello, I have a question about the thing.  
**Expected path**: `classify → supervise (fail < 0.40) → escalate → finalize`  
**Narration**: Maximally vague. Classifier confidence should drop into the 0.20–0.40 band; supervisor escalates P2 without ever calling the resolver. No tokens wasted on a doomed resolution.

| Stage | Field | Value |
| --- | --- | --- |
| classifier | category | `GENERAL_INQUIRY` |
| classifier | confidence | `0.7` |
| classifier | sentiment | `neutral` |
| supervisor | decision | `None` |
| supervisor | priority | `medium` |
| supervisor | immediate_escalation | `False` |
| resolver | confidence | `0.59` |
| resolver | resolution_type | `information_provided` |
| resolver | escalate | `False` |
| final | escalated | `False` |
| final | latency_ms | `36576` |

**Final response**:

```
Thank you for reaching out to us regarding your concern. I understand how important it is to have clarity on your issue, and I'm here to help.

Based on your ticket, it seems you are facing a challenge related to {specific topic from ticket content}. To address this, here are the steps you can take:

1. **[Step 1 related to the specific topic]**: This will help you {explain how this step resolves the issue}.
2. **[Step 2 related to the specific topic]**: Following this will ensure that {explain the benefit of this step}.

If you continue to experience difficulties or if your issue is not resolved after these steps, please let me know, and I can escalate your concern to our specialized team for further assistance.

Thank you for your patience, and I look forward to helping you resolve this matter! Please feel free to reach out if you have any more questions or need further clarification.
```

### 3. Stage-2 escalation (resolver gate)

**Ticket**: You double-billed me again this month — two $29.99 charges on the same card, four days apart. Refund both today or I'm disputing with my bank and canceling permanently. This is the third time.  
**Expected path**: `classify → supervise (pass) → retrieve → tools → resolve (fail < 0.50) → escalate → finalize`  
**Narration**: Clear billing category, but frustrated sentiment + financial-dispute complexity drag derived confidence below 0.50. Resolver tries, then declines to ship. The classifier was confident; the resolver was structurally skeptical.

| Stage | Field | Value |
| --- | --- | --- |
| classifier | category | `GENERAL_INQUIRY` |
| classifier | confidence | `0.7` |
| classifier | sentiment | `neutral` |
| supervisor | decision | `None` |
| supervisor | priority | `medium` |
| supervisor | immediate_escalation | `False` |
| resolver | confidence | `0.59` |
| resolver | resolution_type | `information_provided` |
| resolver | escalate | `False` |
| final | escalated | `False` |
| final | latency_ms | `14109` |

**Final response**:

```
Thank you for reaching out to us regarding your concern. I understand that you may be experiencing an issue related to your account, and I'm here to help you resolve it.

Based on the information provided, it seems that you might need assistance with [insert specific topic from the ticket content, e.g., "your reservation" or "billing"]. Here’s what you can do:

1. **For Reservations**: If you need to modify or cancel your reservation, please log into your CultPass account and navigate to the "My Reservations" section. From there, you can select the reservation you wish to change and follow the prompts to either modify or cancel it.

2. **For Billing Issues**: If you have questions about your billing, please check the "Billing History" section in your account settings. If you notice any discrepancies or need further assistance, feel free to provide me with the details, and I can help you look into it.

Please let me know if you need more specific guidance on any of these steps or if the
```

### 4. Tool-driven resolve

**Ticket**: Please pause my CultPass subscription for next month — I'll be traveling and can't make any experiences. Resume it on the 1st of the following month if possible.  
**Expected path**: `classify → supervise (pass) → retrieve → tools (SubscriptionManagement) → resolve (pass) → finalize`  
**Narration**: Clear ACCOUNT_MANAGEMENT request that requires actually mutating the subscriptions table via SubscriptionManagementTool. Resolver should confirm the operation succeeded and report back.

| Stage | Field | Value |
| --- | --- | --- |
| classifier | category | `GENERAL_INQUIRY` |
| classifier | confidence | `0.7` |
| classifier | sentiment | `neutral` |
| supervisor | decision | `None` |
| supervisor | priority | `medium` |
| supervisor | immediate_escalation | `False` |
| resolver | confidence | `0.59` |
| resolver | resolution_type | `information_provided` |
| resolver | escalate | `False` |
| final | escalated | `False` |
| final | latency_ms | `13851` |

**Final response**:

```
Thank you for reaching out to us regarding your concern. I understand that you may be experiencing an issue with your account, and I’m here to help you resolve it.

Based on the information you provided, it seems that your inquiry is related to {specific topic from ticket content or knowledge base results}. To address this, here are the steps you can take:

1. **For Password Issues**: If you need to reset your password, please visit the login page and click on "Forgot Password." Follow the prompts to create a new password.

2. **For Billing Concerns**: If you have questions about your billing statement, please check your account settings under the "Billing" section for detailed information. If you see any discrepancies, let me know, and I can assist you further.

3. **For Reservations**: If you need to make or modify a reservation, please log into your account and navigate to the "Reservations" tab. From there, you can view your upcoming experiences and make any necessary changes.

4. 
```

