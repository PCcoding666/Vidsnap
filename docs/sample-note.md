# Sample note · Filtering a spreadsheet without losing rows

[Try VidSnap](../README.md#30-second-demo) · [中文指南](zh.md)

This short, hand-written example shows how a tutorial note reads. In a live
export, the image positions below contain local JPEGs. The offline demo
uses a separate synthetic clip and links each observation to its evidence.

---

# Find unpaid invoices in a shared sheet

Use a filter view to see what is overdue while your teammates keep their own
view of the same sheet.

## Takeaways

- Filter by payment status before sorting by date.
- Keep the header row outside the sort.
- Close the filter view to check that all rows are still present.

## Isolate unpaid invoices

Select the whole table, including the column names. Create a filter view,
open **Status** and keep **Unpaid** selected. The rows you hid remain in the
sheet, so you can change the filter later.

> `00:00:18` The Status menu shows a check mark beside Unpaid.

## Put the oldest invoice first

Sort **Due date** in ascending order within the filtered table. Check the
first invoice against its customer name to make sure the columns stayed
together.

> `00:01:04` The earliest due date appears in the first visible row.

## Summary

Save the view as **Unpaid by date**, then close it. When a paid invoice
reappears, you have a quick check that the filter hid it without deleting it.
