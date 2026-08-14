-- eml2md folder action
--
-- Attach this to a Communication folder and every .eml dropped in becomes a
-- dated note folder. Install it with:
--
--     ./install.sh --folder-action "/path/to/Communication"
--
-- The installer rewrites EML2MD_BIN below to point at your checkout, so if you
-- move the checkout, run the installer again.

property EML2MD_BIN : "__EML2MD_BIN__"
property SETTLE_SECONDS : 2
property MAX_WAIT : 120

on adding folder items to thisFolder after receiving addedItems
	repeat with anItem in addedItems
		set itemPath to POSIX path of (anItem as alias)
		if isEml(itemPath) then
			if waitUntilStable(itemPath) then
				convert(itemPath)
			end if
		end if
	end repeat
end adding folder items to

on isEml(itemPath)
	set lowered to do shell script "printf %s " & quoted form of itemPath & " | tr 'A-Z' 'a-z'"
	return lowered ends with ".eml"
end isEml

-- A file synced by iCloud or dragged from Mail can still be growing when the
-- folder action fires. Wait for its size to hold steady before converting.
on waitUntilStable(itemPath)
	set previousSize to -1
	set waited to 0
	repeat while waited < MAX_WAIT
		try
			set currentSize to (do shell script "stat -f%z " & quoted form of itemPath) as integer
		on error
			return false
		end try
		if currentSize = previousSize and currentSize > 0 then return true
		set previousSize to currentSize
		delay SETTLE_SECONDS
		set waited to waited + SETTLE_SECONDS
	end repeat
	return false
end waitUntilStable

on convert(itemPath)
	try
		do shell script quoted form of EML2MD_BIN & " " & quoted form of itemPath & " --quiet"
	on error errorMessage number errorNumber
		if errorNumber is not -128 then
			display notification errorMessage with title "eml2md failed"
		end if
	end try
end convert
