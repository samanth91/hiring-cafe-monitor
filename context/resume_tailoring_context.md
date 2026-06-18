# Resume Tailoring Context

## Profile

- Name: Samanth Nagulapally
- Location: Reston, VA, USA (Open to Relocation)
- Education: MS Electrical and Computer Engineering, IUPUI
- Core identity: Site Reliability / Platform Engineer, 10+ years, AWS EKS, Terraform, Python
- Regulated environments: FINRA, HIPAA (Freddie Mac, healthcare clients)
- Real metrics: 30% faster deployments, 99.9% uptime, 500+ users on migrated platforms
- Confirmed AWS depth: EC2, EKS, Lambda, VPC, IAM, KMS, S3, RDS, Auto Scaling, multi-AZ architectures
- Scripting: Python (primary), PowerShell (Windows automation), Bash/shell
- Linux: RHEL/Red Hat, Ubuntu; incident management and on-call in production
- Containers: EKS (primary), ECS exposure from prior AWS container work

## ATS Optimization Rules (Google recruiter standard)

1. **Mirror the exact job title** in the headline — not a generic "Senior DevOps Engineer".
2. **Use the posting's exact skill names** — write "EKS" not just "Kubernetes", "Service Level Objectives" not just "SLOs" on first mention.
3. **Standard section headers only** — Summary, Experience, Education, Skills. No icons, tables, or columns.
4. **Keyword placement priority** — headline > summary line 1 > most recent job bullets > skills section.
5. **One page density** — 3 summary lines, 4-6 bullets on current role, reorder older roles by relevance.
6. **Metrics beat adjectives** — "cut deployment time 30%" beats "significantly improved deployments".
7. **Never sound AI-generated** — ban these phrases:
   - "results-driven", "passionate about", "leveraging", "synergies", "dynamic environment"
   - "proven track record", "spearheaded innovative", "excited to apply", "targeting this role"
8. **Write like a engineer talking to a engineer** — short sentences, real tools, real incidents, no filler.
9. **Required before preferred** — match mandatory posting keywords first, then nice-to-haves.
10. **File format** — PDF generated from plain YAML via RenderCV parses cleanly in Taleo, Workday, Greenhouse, iCIMS.

## Achievement Bullets (real, reuse when keywords match)

- Automated Kubernetes cluster management on AWS EKS, enabling cross-platform migrations and scaling applications for 500+ users, reducing deployment times by 30%.
- Architected infrastructure-as-code using Terraform and Ansible, minimizing manual errors and improving system reliability in hybrid environments.
- Built CI/CD pipelines with Jenkins and GitHub Actions, achieving seamless releases and 99.9% uptime.
- Developed custom Kubernetes controllers integrating AWS APIs for enhanced service leverage.
- Created Helm charts and reusable templates for microservices deployments, streamlining multi-app rollouts.
- Enhanced security with HashiCorp Vault and AWS services, supporting incident response and root cause analysis for high-velocity resolutions.
- Ran on-call for production EKS clusters, tracked SLOs and error budgets, and wrote blameless postmortems after incidents to cut repeat failures.

## Summary Voice Guide

Good: "Site Reliability Engineer with 10 years running production AWS and EKS platforms in regulated financial environments. Own on-call rotation, incident response, and Terraform-based automation for multi-account infrastructure."

Bad: "Results-driven professional passionate about leveraging cutting-edge cloud technologies in a dynamic environment."

## Workflow

1. Pull full requirements from hiring.cafe (or external URL)
2. Extract ATS keywords from posting
3. Tailor headline, summary, bullets, skills to match — naturally
4. Score keyword coverage; surface missing terms in sidecar .md
5. Generate PDF via RenderCV
6. Apply with tailored resume; track in jobs.db