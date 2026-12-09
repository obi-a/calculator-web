# Reflection

One of the biggest challenges was making input validation dependable. Values such
as `12abc` showed why accepting a numeric prefix is not enough. Checking complete
inputs, division by zero, and non-finite results helped me understand how small
validation decisions affect both correctness and the user's experience.

Another key experience was separating calculation errors from authentication
failures. Invalid input should leave the user signed in, while an expired token
requires login again. Handling these situations separately taught me to think
carefully about what each error means and how the interface should respond. I
also learned to handle empty deletion responses explicitly so a successful action
would not appear to fail.

Writing browser tests changed how I evaluated success. A confirmation message
alone does not prove that data was saved or that another user's records remain
protected. I designed tests around reload persistence, account isolation,
canceled deletion, and recovery from failed requests. Waiting for responses and
visible changes also helped me avoid fragile timing assumptions.

Seeing the tests and CI/CD checks pass was an important deployment milestone.
It reinforced how automated testing and security scanning contribute to release
confidence. I also learned the value of tagging Docker images with a commit SHA,
which makes it possible to trace a published version to the code that passed
verification.
