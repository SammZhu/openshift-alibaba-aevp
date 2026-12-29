audit "file" "aevp-file" {
  options {
    file_path = "/audit/aevp.jsonl"
    mode = "0600"
    log_raw = "false"
  }
}
