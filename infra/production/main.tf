terraform {
  required_version = "~> 1.13.0"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "5.30.0"
    }
  }

  cloud {
    workspaces {
      name = "filmzone-production"
    }
  }
}

locals {
  account_id = "f05d50248c0a88acfb74dcbecaddbc03"
  zone_id    = "5f6ea6f0b837fbea0eaa36afbd4d131f"
  hostname   = "app.filmzone.ca"
  name       = "filmzone-production"
  dns_id     = "7cf08c589c1056f50b04a7788e30c338"
}

variable "enable_worker_route" {
  description = "Attach the Worker after deployment, Access, and the host-specific HTTPS redirect are verified."
  type        = bool
  default     = false
  nullable    = false
}

resource "cloudflare_d1_database" "production" {
  account_id = local.account_id
  name       = local.name

  lifecycle {
    prevent_destroy = true
  }
}

resource "cloudflare_r2_bucket" "resources" {
  account_id = local.account_id
  name       = local.name

  lifecycle {
    prevent_destroy = true
  }
}

resource "cloudflare_r2_managed_domain" "resources" {
  account_id  = local.account_id
  bucket_name = cloudflare_r2_bucket.resources.name
  enabled     = false
}

import {
  to = cloudflare_dns_record.app
  id = "${local.zone_id}/${local.dns_id}"
}

data "cloudflare_dns_record" "app" {
  zone_id       = local.zone_id
  dns_record_id = local.dns_id
}

resource "cloudflare_dns_record" "app" {
  zone_id = local.zone_id
  name    = local.hostname
  type    = "A"
  content = sensitive(data.cloudflare_dns_record.app.content)
  proxied = true
  ttl     = 1

  lifecycle {
    prevent_destroy = true
    # The existing origin is the fallback when the Worker route is detached.
    ignore_changes = [content]

    precondition {
      condition     = data.cloudflare_dns_record.app.name == local.hostname && data.cloudflare_dns_record.app.type == "A"
      error_message = "The import must match the existing app.filmzone.ca A record."
    }
  }
}

resource "cloudflare_workers_route" "app" {
  count = var.enable_worker_route ? 1 : 0

  zone_id = cloudflare_dns_record.app.zone_id
  pattern = "https://${cloudflare_dns_record.app.name}/*"
  script  = local.name
}

output "d1_database_id" {
  description = "Production DB binding ID for Wrangler."
  value       = cloudflare_d1_database.production.id
}
