const bulkAction = document.getElementById('bulk-action');
if (bulkAction) {
  function showBulkField() {
    document.querySelectorAll('.bulk-field').forEach(function (field) {
      field.hidden = field.dataset.action !== bulkAction.value;
    });
  }
  bulkAction.addEventListener('change', showBulkField);
  showBulkField();
}
